"""Server-side, application-only release switching. Never runs database commands.

The caller supplies an immutable, CI-verified package and a complete baseline.
All persistent data, images, environment files, images and public config remain
in place. Work/rollback files belong outside the site's indexed backup tree.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import signal
import shutil
import subprocess
import tarfile
import tempfile
import time
from urllib.parse import urlsplit

MANIFEST = "public-html-release.json"
SHA256 = re.compile(r"[a-f0-9]{64}\Z")
GIT_SHA = re.compile(r"[a-f0-9]{40}\Z")
REHEARSAL_SITE = "/opt/humorpedia-test-20261207"
REHEARSAL_ORIGIN = "https://77.105.139.231"
REHEARSAL_BASE = "9306643b271e44843f5e06d607769f51ad4f8f4c"
REHEARSAL_TARGET = "c09daa3aafba9c8349a9425b6231d860a434687e"


class ValidationError(RuntimeError):
    pass


def require(ok, reason):
    if not ok:
        raise ValidationError(reason)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode()).hexdigest()


def safe_path(name):
    require(isinstance(name, str) and bool(name), "Empty/non-string package path")
    path = PurePosixPath(name)
    require(not path.is_absolute() and not any(p in ("", ".", "..") for p in name.split("/"))
            and "\\" not in name and ":" not in name and "\x00" not in name,
            "Unsafe package path")
    return path


def checked_path(path):
    path = Path(path)
    require(".." not in path.parts, "Refusing parent traversal")
    require(not any(p.is_symlink() for p in (path, *path.parents)), "Refusing symlink path")
    return path


def put(path, data, mode=0o644):
    path = checked_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def put_bound(path, data):
    path = checked_path(path)
    require(path.is_file() and path.stat().st_nlink == 1, "Missing/linked bind-mounted file")
    inode = path.stat().st_ino
    with path.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    require(path.stat().st_ino == inode, "Bind-mounted inode changed")


def json_put(path, value):
    put(path, (json.dumps(value, sort_keys=True, indent=2) + "\n").encode(), 0o600)


def validate_hashes(files, backend=False):
    require(isinstance(files, dict) and bool(files), "Missing complete file hash map")
    for name, value in files.items():
        safe_path(name)
        require(isinstance(value, str) and SHA256.fullmatch(value), "Invalid file hash")
        if backend:
            require(runtime_path(name), "Unexpected backend runtime path: " + name)


def runtime_path(name):
    parts = safe_path(name).parts
    return (name.startswith("backend/") and "tests" not in parts
            and "__pycache__" not in parts and not name.endswith((".md", ".pyc"))
            and not any(p.startswith((".release-canary-", ".daily-canary-")) for p in parts)
            and not any(p == ".env" or p.startswith(".env.") for p in parts))


def validate_metadata(meta, *, stage_rehearsal=False):
    require(isinstance(meta, dict), "Metadata must be an object")
    require(type(meta.get("schema")) is int and meta["schema"] in (1, 2), "Unsupported metadata schema")
    for name in ("git", "base"):
        require(isinstance(meta.get(name), str) and GIT_SHA.fullmatch(meta[name]), "Invalid " + name)
    for name in ("previous_release", "previous_gateway", "previous_analytics", "release", "package_sha"):
        require(isinstance(meta.get(name), str) and SHA256.fullmatch(meta[name]), "Invalid " + name)
    require(type(meta.get("package_bytes")) is int and 0 < meta["package_bytes"] <= 512 * 1024 * 1024,
            "Invalid package size")
    validate_hashes(meta.get("baseline_backend_files"), backend=True)
    validate_hashes(meta.get("backend_files"), backend=True)
    before, after = meta["baseline_backend_files"], meta["backend_files"]
    changes = {p: {"before": before.get(p), "after": after.get(p)}
               for p in sorted(set(before) | set(after)) if before.get(p) != after.get(p)}
    require(meta.get("backend_changes") == changes, "Backend diff does not match complete maps")
    # Changes to startup/data/configuration cannot be made safe by an app-file rollback.
    sensitive = re.compile(r"(^|/)(requirements[^/]*|Dockerfile[^/]*|pyproject\.toml|poetry\.lock|Pipfile[^/]*|"
                           r"\.env[^/]*|config[^/]*|migrations?|fixtures?|seed[^/]*)(/|$)", re.I)
    forbidden = {"backend/server.py", "backend/utils/database.py", "backend/utils/auth.py",
                 "backend/services/admin_bootstrap.py", "backend/services/competitions.py",
                 "backend/services/memberships.py", "backend/services/show_appearances.py",
                 "backend/services/source_import_scheduler.py", "backend/services/views_counter.py"}
    # A single coordinator-reviewed historical stage checkpoint needs its full
    # compatible backend. Startup AST identity was checked before this allowance.
    # The Switch constructor additionally binds it to the exact stage site/origin.
    if stage_rehearsal:
        require(meta["base"] == REHEARSAL_BASE and meta["git"] == REHEARSAL_TARGET,
                "Invalid one-off stage rehearsal identity")
        forbidden -= {"backend/server.py", "backend/services/competitions.py",
                      "backend/services/memberships.py"}
    rehearsal_files = {"backend/data/public_static_pages.json", "backend/scripts/apply_city_illustrations.py",
                       "backend/scripts/backfill_membership_tags.py"} if stage_rehearsal else set()
    for name in changes:
        require(name in rehearsal_files or (name not in forbidden and not sensitive.search(name)
                and not name.startswith(("backend/data/", "backend/scripts/"))),
                "Unsafe unattended runtime change: " + name)
    if "gateway_config_sha" in meta:
        require(meta["gateway_config_sha"] == meta["previous_analytics"], "Public config changes require manual release")
    return meta


def validate_build(folder, revision=None):
    folder = checked_path(folder)
    require(folder.is_dir(), "Missing build directory")
    info = json.loads(checked_path(folder / MANIFEST).read_bytes())
    require(isinstance(info, dict), "Build manifest must be an object")
    require(type(info.get("schema_version")) is int and info["schema_version"] == 1, "Unsupported build schema")
    validate_hashes(info.get("files"))
    require(info.get("release_id") == canonical(info["files"]), "Invalid build manifest")
    require(revision is None or info["release_id"] == revision, "Build release mismatch")
    actual = set()
    for path in folder.rglob("*"):
        require(not path.is_symlink(), "Build symlink")
        if path.is_file():
            actual.add(path.relative_to(folder).as_posix())
    require(actual == set(info["files"]) | {MANIFEST}, "Extra/missing build files")
    for name, expected in info["files"].items():
        require(digest(checked_path(folder / name)) == expected, "Build hash mismatch: " + name)
    return info


def shadow_config(final):
    result, native, api = [], 0, 0
    for block in re.split(r"(?m)(?=^    location )", final):
        location = block.split("{", 1)[0].strip()
        if location in ("location ~ ^/(people|articles)/[^/]+/?$", "location = /robots.txt",
                        "location = /sitemap.xml", "location /"):
            require(block.count("proxy_pass http://backend:8001;") == 1, "Unsupported native gateway")
            block = block.replace("proxy_pass http://backend:8001;", "proxy_pass http://backend:18002;")
            native += 1
        elif location == "location ~* ^/(api|media|images|uploads)(/|$)":
            require(block.count("proxy_pass http://backend:8001;") == 1, "Unsupported API gateway")
            for narrow in ("location = /api/public-page-metadata", r"location ~ ^/api/content/kvn/[^/]+/seasons-nav$"):
                result.append(block.replace(location, narrow, 1).replace("proxy_pass http://backend:8001;",
                                                                          "proxy_pass http://backend:18002;"))
            api += 1
        result.append(block)
    require(native == 4 and api == 1, "Unsupported gateway layout")
    return "".join(result)


class Switch:
    def __init__(self, meta, site, work_dir, public_url, base_git=None, metadata_path=None):
        self.site = checked_path(Path(site).absolute())
        self.work = checked_path(Path(work_dir).absolute())
        require(self.site.is_dir() and self.site != Path(self.site.anchor), "Invalid site root")
        require(self.work != self.site and self.site not in self.work.parents, "Work directory must be outside site")
        parsed = urlsplit(public_url)
        require(parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username
                and not parsed.password and not parsed.query and not parsed.fragment
                and parsed.path in ("", "/"), "Invalid public origin")
        self.public_url = public_url.rstrip("/")
        require(base_git is None or GIT_SHA.fullmatch(base_git), "Invalid checkpoint Git SHA")
        self.base_git = base_git
        rehearsal = (str(self.site) == REHEARSAL_SITE and self.public_url == REHEARSAL_ORIGIN
                     and self.base_git == REHEARSAL_BASE and isinstance(meta, dict)
                     and meta.get("base") == REHEARSAL_BASE and meta.get("git") == REHEARSAL_TARGET)
        self.stage_rehearsal = rehearsal
        self.meta = validate_metadata(meta, stage_rehearsal=rehearsal) if meta is not None else None
        self.metadata_path = Path(metadata_path) if metadata_path is not None else None
        candidates = [p for p in (self.site / "ops/compose.yml", self.site / "compose.yml") if p.is_file()]
        require(bool(candidates), "Missing production/stage Compose file")
        require(len(candidates) == 1 or candidates[0].read_bytes() == candidates[1].read_bytes(),
                "Conflicting Compose files")
        self.compose = checked_path(candidates[0])
        self.build = self.site / "build"
        self.code = self.site / "code"
        self.gateway = self.site / "gateway/stage-gateway.conf"
        self.overlay = self.site / "gateway/config.js"
        self.marker = self.site / "ops/release.json"
        self.edge = self.site / "ops/domain-edge-state.json"
        self.front_build = None
        self.services = None
        if self.meta:
            self.folder = self.work / self.meta["git"]
            self.stage, self.save = self.folder / "candidate", self.folder / "before"
            self.canary = self.code / "backend" / (".daily-canary-" + self.meta["git"][:16])
            self.pidfile = "/tmp/humorpedia-daily-canary-" + self.meta["git"][:16] + ".pid"

    def run(self, *cmd, timeout=20):
        deadline = getattr(self, "_command_deadline", None)
        if deadline is not None:
            remaining = deadline - time.monotonic()
            require(remaining > 0, "Readiness deadline expired")
            timeout = min(timeout, remaining)
        process = subprocess.Popen([str(x) for x in cmd], cwd=self.site, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, start_new_session=(os.name == "posix"))
        try:
            stdout, _stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            # Docker may spawn the Compose plugin. Kill this command's host
            # process group, never the service/container or the transaction.
            if os.name == "posix":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                process.kill()
            process.communicate(timeout=2)
            raise
        # Do not include output: Docker/env validation errors may contain private settings.
        require(process.returncode == 0, "Command failed: " + str(cmd[0]))
        return stdout

    def dc(self, *args):
        return self.run("docker", "compose", "--project-directory", self.site, "-f", self.compose, *args)

    def app(self, *args):
        return self.dc("exec", "-T", "backend", *args)

    def topology(self):
        services = set(self.dc("ps", "--format", "{{.Service}}").decode().splitlines())
        require(services in ({"backend", "frontend"}, {"backend", "frontend", "mongodb"}), "Unexpected services")
        inspected = {}
        template = ('{"mounts":{{json .Mounts}},"working_dir":{{json .Config.WorkingDir}},'
                    '"command":{{json .Config.Cmd}},"image":{{json .Config.Image}},"image_id":{{json .Image}}}')
        for name in ("backend", "frontend"):
            identity = self.dc("ps", "-q", name).decode().strip()
            require(re.fullmatch(r"[a-f0-9]{12,64}", identity), "Expected one running container")
            inspected[name] = json.loads(self.run("docker", "inspect", "--format", template, identity))
        mounts = {name: {v["Destination"]: v for v in inspected[name]["mounts"]}
                  for name in ("backend", "frontend")}
        expected = (("backend", "/release/backend", self.code / "backend"),
                    ("backend", "/opt/public-html/build", self.build),
                    ("frontend", "/usr/share/nginx/html/config.js", self.overlay),
                    ("frontend", "/etc/nginx/conf.d/default.conf", self.gateway))
        for service, target, source in expected:
            mount = mounts[service].get(target, {})
            require(mount.get("Type") == "bind" and mount.get("RW") is False
                    and Path(mount.get("Source", "")).absolute() == source, "Unexpected mount: " + target)
            checked_path(source)
        front = mounts["frontend"].get("/usr/share/nginx/html", {})
        self.front_build = checked_path(Path(front.get("Source", "")))
        require(front.get("Type") == "bind" and front.get("RW") is False
                and self.front_build in (self.build, self.site / "web-build"), "Unexpected frontend build mount")
        require(inspected["backend"].get("working_dir") == "/release/backend", "Unexpected backend directory")
        command = inspected["backend"].get("command", [])
        require(isinstance(command, list) and command[0] == "gunicorn" and "server:app" in command
                and "--workers" in command and command[command.index("--workers") + 1] == "1"
                and "--preload" not in command, "Expected one non-preloaded Gunicorn worker")
        self.services = services
        result = {"compose": str(self.compose), "compose_sha256": digest(self.compose),
                "services": sorted(self.services),
                "backend_image": inspected["backend"].get("image"), "frontend_image": inspected["frontend"].get("image"),
                "backend_image_id": inspected["backend"].get("image_id"),
                "frontend_image_id": inspected["frontend"].get("image_id"),
                "frontend_build": str(self.front_build)}
        self.topology_identity = result
        return result

    def protected_config(self):
        return {str(path.relative_to(self.site)): digest(checked_path(path))
                for path in (self.site / ".env", self.site / "ops/app.env", self.site / "gateway/edge.sh",
                             self.site / "compose.yml", self.site / "ops/compose.yml") if path.is_file()}

    def backend_files(self):
        result = {}
        checked_path(self.code / "backend")
        for path in (self.code / "backend").rglob("*"):
            name = path.relative_to(self.code).as_posix()
            if runtime_path(name):
                require(not path.is_symlink(), "Runtime symlink")
                if path.is_file():
                    result[name] = digest(path)
        return result

    def verify_backend(self, expected, allow_lf=True):
        actual = self.backend_files()
        require(set(actual) == set(expected), "Extra/missing backend runtime files")
        for name, value in expected.items():
            if actual[name] != value:
                require(allow_lf and hashlib.sha256((self.code / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == value,
                        "Runtime baseline mismatch: " + name)
        return actual

    def backend_get(self, port, path, revision, original=None, headers=False):
        args = ["curl", "-fsS", "--max-time", "15", "-H", "Host: " + urlsplit(self.public_url).netloc,
                "-H", "X-Humorpedia-Release: " + revision]
        if original is not None:
            args += ["-H", "X-Humorpedia-Original-URI: " + original]
        if headers:
            args += ["-i"]
        return self.app(*args, "http://127.0.0.1:" + str(port) + path)

    def ready(self, port, revision):
        headers, body = self.backend_get(port, "/_internal/public-html/state", revision, headers=True).split(b"\r\n\r\n", 1)
        match = re.search(rb"(?im)^x-humorpedia-release: *([a-f0-9]{64})\r?$", headers)
        result = json.loads(body)
        return (match is not None and match[1].decode() == revision and result.get("status") == "ready"
                and isinstance(result.get("indexing_enabled"), bool))

    def retry(self, function, timeout=45, label="readiness"):
        deadline = time.monotonic() + timeout
        previous = getattr(self, "_command_deadline", None)
        self._command_deadline = min(deadline, previous) if previous is not None else deadline
        last_error = None
        try:
            while time.monotonic() < self._command_deadline:
                try:
                    if function():
                        return
                except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
                    last_error = str(error) if isinstance(error, ValidationError) else type(error).__name__
                remaining = self._command_deadline - time.monotonic()
                if remaining > 0:
                    time.sleep(min(.35, remaining))
            detail = ": " + last_error if last_error else ""
            raise ValidationError(f"{label} timed out{detail}")
        finally:
            self._command_deadline = previous

    def worker_state(self, previous=None):
        # Read only process metadata, never environment/credentials. Start ticks
        # identify the process even if a kernel reuses its PID during recovery.
        code = ('from pathlib import Path;import json,os,re;prior=' + repr(previous or []) + '\n'
                'def identity(pid):\n'
                ' try:\n'
                '  raw=Path(f"/proc/{pid}/stat").read_text().rsplit(")",1)[1].split()\n'
                '  return {"pid":pid,"start":raw[19],"state":raw[0]}\n'
                ' except FileNotFoundError:return None\n'
                'master=Path("/proc/1/cmdline").read_bytes()\n'
                'if b"gunicorn" not in master or b"server:app" not in master:raise RuntimeError("Unexpected master")\n'
                'workers=[]\n'
                'for proc in Path("/proc").iterdir():\n'
                ' if not proc.name.isdigit() or proc.name in ("1",str(os.getpid())):continue\n'
                ' try:\n'
                '  status=(proc/"status").read_text();cmd=(proc/"cmdline").read_bytes()\n'
                '  argv=cmd.split(b"\\0");head=argv[0];gunicorn=b"gunicorn" in head or (len(argv)>1 and argv[1].rsplit(b"/",1)[-1]==b"gunicorn")\n'
                '  if re.search(r"(?m)^PPid:\\s+1$",status) and gunicorn:\n'
                '   value=identity(int(proc.name))\n'
                '   if value is not None and value["state"]!="Z":workers.append(value)\n'
                ' except FileNotFoundError:continue\n'
                'alive=[]\n'
                'for old in prior:\n'
                ' now=identity(old["pid"])\n'
                ' if now is not None and now["start"]==old["start"] and now["state"]!="Z":alive.append(old)\n'
                'print(json.dumps({"master":identity(1),"workers":workers,"previous_alive":alive}))')
        state = json.loads(self.app("python", "-c", code))
        require(isinstance(state, dict) and state.get("master", {}).get("pid") == 1
                and isinstance(state.get("workers"), list) and isinstance(state.get("previous_alive"), list),
                "Invalid Gunicorn process state")
        for item in [state["master"], *state["workers"], *state["previous_alive"]]:
            require(type(item.get("pid")) is int and item["pid"] > 0
                    and isinstance(item.get("start"), str) and item["start"].isdigit(), "Invalid worker identity")
        return state

    def reload_worker(self, revision, recovery=False):
        before = self.worker_state()
        require(len(before["workers"]) == 1 or (recovery and len(before["workers"]) <= 2),
                "Expected one current Gunicorn worker")
        previous = before["workers"]
        self.app("sh", "-c", "kill -HUP 1")

        def new_worker_ready():
            current = self.worker_state(previous)
            same_master = current["master"]["start"] == before["master"]["start"]
            new_worker = (len(current["workers"]) == 1
                          and all((current["workers"][0]["pid"], current["workers"][0]["start"])
                                  != (old["pid"], old["start"]) for old in previous))
            return (same_master and new_worker and not current["previous_alive"]
                    and self.ready(8001, revision))

        self.retry(new_worker_ready, label="Gunicorn worker replacement")

    def public(self, path):
        return self.run("curl", "-fsS", "--compressed", "--max-time", "15", self.public_url + path)

    def verify_overlay(self):
        expected = self.meta["previous_analytics"]
        require(digest(self.overlay) == expected, "Public config changed")
        # The original isolated stage container still binds a previous inode for
        # this file. Preserve both recorded versions in that one rehearsal only.
        visible = (
            "11c353403b64f93491150ed029ed13ed09b32a90b2fbfa2b9b7892326dd378b0"
            if self.stage_rehearsal else expected
        )
        require(self.dc("exec", "-T", "frontend", "sha256sum", "/usr/share/nginx/html/config.js").decode().split()[0] == visible,
                "Mounted public config changed")
        require(hashlib.sha256(self.public("/config.js")).hexdigest() == visible, "Public config mismatch")

    def health(self):
        states = dict(line.split() for line in self.dc("ps", "--format", "{{.Service}} {{.Health}}").decode().splitlines())
        require(set(states) == self.services and all(x == "healthy" for x in states.values()), "Container health failed")
        return states

    def verify_native(self, port, revision):
        for path in ("/", "/kvn/vl-kvn/vl-2009", "/kvn/vl-kvn/vl-2010"):
            body = self.backend_get(port, "/_internal/public-html/dispatch", revision, original=path)
            require(b'id="html-pilot-fallback"' in body and b'id="root"' in body, "Native fallback missing")
            if path == "/" and self.meta.get("home_ssr"):
                require(b'id="hp-home-data"' in body and b"hp-native-home" in body, "Native home missing")
        nav = json.loads(self.backend_get(port, "/api/content/kvn/vl-kvn/seasons-nav", revision))
        require(isinstance(nav.get("items"), list) and bool(nav["items"]), "Season navigation unavailable")

    def verify_public(self, revision):
        require(self.ready(8001, revision), "Active worker release mismatch")
        self.verify_overlay()
        entry = re.search(rb'(?:src|href)="(/assets/index-[\w-]+\.js)"', (self.build / "index.html").read_bytes())
        require(entry is not None, "Built entry asset missing")
        for path in ("/", "/kvn/vl-kvn/vl-2009", "/kvn/vl-kvn/vl-2010"):
            body = self.public(path)
            require(b'id="html-pilot-fallback"' in body and entry[1] in body, "Public release mismatch on " + path)
        require(json.loads(self.public("/api/ready"))["status"] in ("ok", "ready", "healthy"), "Public API unready")
        require(hashlib.sha256(self.public(entry[1].decode())).hexdigest() == digest(self.build / entry[1].decode().lstrip("/")),
                "Public entry asset mismatch")

    def build_roots(self):
        return list(dict.fromkeys((self.build, self.front_build)))

    def inventory(self):
        topology = self.topology()
        info = validate_build(self.build)
        for root in self.build_roots():
            require(validate_build(root) == info, "Backend/frontend build mismatch")
        record = json.loads(self.marker.read_bytes()) if self.marker.is_file() else None
        backend = self.backend_files()
        normalized = {name: hashlib.sha256((self.code / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                      for name in backend}
        return {"schema": 1, "site": str(self.site), "git": record.get("git") if record else self.base_git,
                "release_marker_present": record is not None, "release": info["release_id"],
                "previous_release": info["release_id"], "previous_gateway": digest(self.gateway),
                "previous_analytics": digest(self.overlay),
                "frontend_manifest": info, "backend_files": backend, "backend_lf_files": normalized,
                "gateway_sha256": digest(self.gateway), "analytics_sha256": digest(self.overlay),
                "topology": topology, "health": self.health(), "ready": self.ready(8001, info["release_id"])}

    def baseline(self):
        self.topology()
        require(digest(self.gateway) == self.meta["previous_gateway"], "Gateway baseline changed")
        if self.marker.is_file():
            record = json.loads(self.marker.read_bytes())
            require(record.get("git") == self.meta["base"] and record.get("frontend_release") == self.meta["previous_release"],
                    "Active baseline marker changed")
        else:
            require(self.base_git == self.meta["base"], "Missing explicit stage Git checkpoint")
        for root in self.build_roots():
            validate_build(root, self.meta["previous_release"])
        actual = self.verify_backend(self.meta["baseline_backend_files"])
        require(self.ready(8001, self.meta["previous_release"]), "Old release is not ready")
        pins = re.findall(r'X-Humorpedia-Release\s+"([a-f0-9]{64})"', self.gateway.read_text())
        require(bool(pins) and set(pins) == {self.meta["previous_release"]}, "Gateway release pins do not match baseline")
        self.verify_overlay()
        self.verify_public(self.meta["previous_release"])
        self.health()
        return actual

    def write_gateway(self, data):
        put_bound(self.gateway, data)
        self.dc("exec", "-T", "frontend", "nginx", "-t")
        self.dc("exec", "-T", "frontend", "nginx", "-s", "reload")

    def prepare(self):
        actual = self.baseline()
        require(not self.folder.exists(), "Release work directory already exists; inspect/recover it")
        archive = (self.metadata_path.parent if self.metadata_path is not None else self.work) / "release.tar.gz"
        checked_path(archive)
        require(archive.stat().st_size == self.meta["package_bytes"] and digest(archive) == self.meta["package_sha"], "Package identity mismatch")
        self.work.mkdir(parents=True, exist_ok=True, mode=0o700)
        require(shutil.disk_usage(self.work).free > max(512 * 1024 * 1024, archive.stat().st_size * 8), "Insufficient rollback disk space")
        self.stage.mkdir(parents=True, mode=0o700)
        with tarfile.open(archive) as tar:
            seen, total = set(), 0
            for item in tar.getmembers():
                safe_path(item.name)
                require(item.isfile() and item.name not in seen, "Nonregular/duplicate package member")
                require(item.name == "artifact.json" or item.name.startswith(("backend/", "build/")), "Unexpected package member")
                seen.add(item.name)
                total += item.size
            require(total <= 2 * 1024 * 1024 * 1024, "Oversized package expansion")
            # Compressed size alone does not bound staging, canary and both
            # frontend preimages. Keep reserve on every filesystem we write.
            required = max(512 * 1024 * 1024, total * 4 + 256 * 1024 * 1024)
            require(all(shutil.disk_usage(path).free > required for path in (self.work, self.site)),
                    "Insufficient expanded staging/rollback disk space")
            tar.extractall(self.stage, filter="data")
        info = validate_build(self.stage / "build", self.meta["release"])
        expected = set(self.meta["backend_files"]) | {"build/" + n for n in info["files"]} | {"build/" + MANIFEST}
        require(seen in (expected, expected | {"artifact.json"}), "Package files do not match exact manifests")
        for name, value in self.meta["backend_files"].items():
            require(digest(self.stage / name) == value, "Candidate backend mismatch: " + name)
        if "artifact.json" in seen:
            embedded = json.loads((self.stage / "artifact.json").read_bytes())
            require(embedded == {k: v for k, v in self.meta.items() if k not in ("package_sha", "package_bytes")}, "Embedded metadata mismatch")
        before = validate_build(self.build, self.meta["previous_release"])
        for name, value in before["files"].items():
            if name.startswith("assets/"):
                require(info["files"].get(name) == value, "Published immutable asset lost/changed")
        changes = sorted(p for p in set(before["files"]) | set(info["files"]) if before["files"].get(p) != info["files"].get(p))
        self.save.mkdir(mode=0o700)
        snapshots = {}
        for key, path in (("gateway.conf", self.gateway), ("config.js", self.overlay), ("release.json", self.marker), ("edge.json", self.edge)):
            require(not path.is_symlink(), "State marker symlink")
            snapshots[key] = digest(path) if path.is_file() else None
            if path.is_file():
                put(self.save / key, path.read_bytes(), 0o600)
        for index, root in enumerate(self.build_roots()):
            put(self.save / str(index) / MANIFEST, (root / MANIFEST).read_bytes(), 0o600)
            for name in changes:
                if (root / name).is_file():
                    put(self.save / str(index) / name, (root / name).read_bytes())
        for name, value in self.meta["backend_changes"].items():
            if value["before"] is not None:
                put(self.save / name, (self.code / name).read_bytes())
        final = self.gateway.read_text().replace(self.meta["previous_release"], self.meta["release"])
        require(self.meta["release"] in final and (self.meta["previous_release"] == self.meta["release"]
                or self.meta["previous_release"] not in final), "Release header replacement failed")
        put(self.folder / "gateway-final.conf", final.encode())
        put(self.folder / "gateway-handoff.conf", shadow_config(final).encode())
        require(not self.canary.exists(), "Canary directory already exists")
        shutil.copytree(self.stage / "backend", self.canary)
        shutil.copytree(self.stage / "build", self.canary / ".frontend-build")
        prepared = {"git": self.meta["git"], "package_sha": self.meta["package_sha"], "backend_before": actual,
                    "build_changes": changes, "build_roots": [str(p) for p in self.build_roots()], "snapshots": snapshots,
                    "topology": self.topology_identity, "protected_config": self.protected_config(),
                    "gateway_final": digest(self.folder / "gateway-final.conf"),
                    "gateway_handoff": digest(self.folder / "gateway-handoff.conf")}
        json_put(self.folder / "metadata.json", self.meta)
        json_put(self.folder / "prepared.json", prepared)
        return {"prepared": True, "git": self.meta["git"], "backup": str(self.save)}

    def prepared(self):
        checked_path(self.folder)
        require(json.loads((self.folder / "metadata.json").read_bytes()) == self.meta, "Frozen metadata changed")
        result = json.loads((self.folder / "prepared.json").read_bytes())
        require(result["git"] == self.meta["git"] and result["package_sha"] == self.meta["package_sha"], "Prepared identity mismatch")
        require(result["build_roots"] == [str(p) for p in self.build_roots()], "Build topology changed")
        require(result["topology"] == self.topology_identity and result["protected_config"] == self.protected_config(),
                "Protected runtime configuration changed")
        for key, value in result["snapshots"].items():
            require(value is None or digest(self.save / key) == value, "Rollback snapshot changed")
        for name in ("final", "handoff"):
            require(digest(self.folder / ("gateway-" + name + ".conf")) == result["gateway_" + name], "Prepared gateway changed")
        for index, root in enumerate(self.build_roots()):
            old = json.loads((self.save / str(index) / MANIFEST).read_bytes())
            require(old["release_id"] == self.meta["previous_release"] == canonical(old["files"]), "Rollback manifest changed")
            for name in result["build_changes"]:
                if name in old["files"]:
                    require(digest(self.save / str(index) / name) == old["files"][name], "Rollback build bytes changed")
        for name, change in self.meta["backend_changes"].items():
            if change["before"] is not None:
                require(digest(self.save / name) == result["backend_before"][name], "Rollback backend bytes changed")
        return result

    def start_canary(self):
        source = "/release/backend/" + self.canary.name
        check = "import os;\nif os.path.lexists(" + repr(self.pidfile) + "):raise RuntimeError('Canary PID exists')"
        self.app("python", "-c", check)
        # Exclusive/no-follow creation prevents /tmp links from redirecting writes.
        code = ("import os,sys;source=" + repr(source) + ";os.chdir(source);"
                "fd=os.open(" + repr(self.pidfile) + ",os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600);"
                "os.write(fd,str(os.getpid()).encode());os.close(fd);"
                "os.environ['PYTHONPATH']=source;os.environ['PUBLIC_HTML_BUILD_DIR']=source+'/.frontend-build';"
                "os.execv(sys.executable,[sys.executable,'-m','uvicorn','server:app','--host','0.0.0.0',"
                "'--port','18002','--lifespan','off','--no-access-log'])")
        self.dc("exec", "-d", "-T", "backend", "python", "-c", code)

    def stop_canary(self):
        source = "/release/backend/" + self.canary.name
        code = ('from pathlib import Path;import os,signal,socket,stat,sys,time;p=Path(' + repr(self.pidfile) + ');\n'
                'def listening():\n s=socket.socket();s.settimeout(.2);r=s.connect_ex(("127.0.0.1",18002));s.close();return r==0\n'
                'def stopped(pid):\n'
                ' try:return Path(f"/proc/{pid}/stat").read_text().split()[2]=="Z"\n'
                ' except FileNotFoundError:return True\n'
                'if not os.path.lexists(p):\n'
                ' if listening():raise RuntimeError("Canary listener has no owned PID")\n'
                ' sys.exit()\n'
                'if not stat.S_ISREG(p.lstat().st_mode) or p.stat().st_nlink!=1:raise RuntimeError("Unsafe PID file")\n'
                'pid=int(p.read_text());proc=Path(f"/proc/{pid}/cmdline");\n'
                'if proc.exists():\n'
                ' cmd=proc.read_bytes().split(b"\\0")\n'
                ' if b"uvicorn" not in cmd or b"18002" not in cmd or b"--lifespan" not in cmd'
                ' or Path(f"/proc/{pid}/cwd").resolve()!=Path(' + repr(source) + '):raise RuntimeError("Unowned canary PID")\n'
                ' os.kill(pid,signal.SIGTERM)\n'
                'for _ in range(100):\n'
                ' if stopped(pid) and not listening():p.unlink();sys.exit()\n'
                ' time.sleep(.1)\n'
                'raise RuntimeError("Canary did not stop")')
        self.app("python", "-c", code)

    def remove_canary(self):
        if not self.canary.exists():
            return
        checked_path(self.canary)
        require(self.canary.parent == self.code / "backend"
                and self.canary.name == ".daily-canary-" + self.meta["git"][:16], "Unsafe canary cleanup target")
        validate_build(self.canary / ".frontend-build", self.meta["release"])
        expected = {name.removeprefix("backend/"): value for name, value in self.meta["backend_files"].items()}
        front = json.loads((self.canary / ".frontend-build" / MANIFEST).read_bytes())
        expected.update({".frontend-build/" + name: value for name, value in front["files"].items()})
        expected[".frontend-build/" + MANIFEST] = digest(self.stage / "build" / MANIFEST)
        files, directories = {}, set()
        for path in self.canary.rglob("*"):
            checked_path(path)
            if path.is_file():
                files[path.relative_to(self.canary).as_posix()] = digest(path)
            elif path.is_dir():
                directories.add(path.relative_to(self.canary).as_posix())
            else:
                raise ValidationError("Nonregular canary cleanup entry")
        expected_directories = {parent.as_posix() for name in expected for parent in PurePosixPath(name).parents
                                if parent.as_posix() != "."}
        require(files == expected and directories == expected_directories, "Changed canary files block cleanup")
        # Unlink only the verified owned files, then empty directories; no recursive delete.
        for name in files:
            (self.canary / name).unlink()
        for name in sorted(directories, key=lambda value: len(PurePosixPath(value).parts), reverse=True):
            (self.canary / name).rmdir()
        self.canary.rmdir()

    def activate(self):
        actual = self.baseline()
        prepared = self.prepared()
        require(actual == prepared["backend_before"], "Prepared runtime changed")
        require(not (self.folder / "activation-started.json").exists(), "Activation already attempted; inspect state/rollback")
        validate_build(self.stage / "build", self.meta["release"])
        for name, value in self.meta["backend_files"].items():
            require(digest(self.stage / name) == value and digest(self.canary / name.removeprefix("backend/")) == value,
                    "Prepared candidate changed")
        validate_build(self.canary / ".frontend-build", self.meta["release"])
        started = datetime.now(timezone.utc).isoformat()
        shadow, mutated, cleanup_safe = False, False, True
        try:
            shadow = True
            self.start_canary()
            self.retry(lambda: self.ready(18002, self.meta["release"]), label="canary startup")
            self.verify_native(18002, self.meta["release"])
            json_put(self.folder / "activation-started.json", {"started": started})
            mutated = True
            for root in self.build_roots():
                for name in prepared["build_changes"]:
                    candidate = self.stage / "build" / name
                    if candidate.is_file():
                        # The live overlay is mounted separately at gateway/config.js.
                        put(root / name, candidate.read_bytes())
                    else:
                        checked_path(root / name).unlink()
                put(root / MANIFEST, (self.stage / "build" / MANIFEST).read_bytes())
                validate_build(root, self.meta["release"])
            self.write_gateway((self.folder / "gateway-handoff.conf").read_bytes())
            require(b'id="html-pilot-fallback"' in self.public("/"), "Canary public handoff failed")
            for name, change in self.meta["backend_changes"].items():
                if change["after"] is None:
                    checked_path(self.code / name).unlink()
                else:
                    put(self.code / name, (self.stage / name).read_bytes())
            self.reload_worker(self.meta["release"])
            self.verify_native(8001, self.meta["release"])
            self.write_gateway((self.folder / "gateway-final.conf").read_bytes())
            self.retry(lambda: self.verify_public(self.meta["release"]) is None, label="candidate HTTPS verification")
            self.verify_backend(self.meta["backend_files"])
            health = self.health()
            record = json.loads((self.save / "release.json").read_bytes()) if prepared["snapshots"]["release.json"] else {}
            record.update(git=self.meta["git"], frontend_release=self.meta["release"])
            json_put(self.marker, record)
            if prepared["snapshots"]["edge.json"]:
                edge = json.loads((self.save / "edge.json").read_bytes())
                edge.setdefault("hashes", {})["gateway"] = digest(self.gateway)
                json_put(self.edge, edge)
            receipt = {"started": started, "utc": datetime.now(timezone.utc).isoformat(), "git": self.meta["git"],
                       "release": self.meta["release"], "previous_git": self.meta["base"],
                       "previous_release": self.meta["previous_release"], "gateway": digest(self.gateway),
                       "analytics": digest(self.overlay), "package_sha": self.meta["package_sha"],
                       "backup": str(self.save), "health": health, "database_media_commands": False}
            json_put(self.folder / "receipt.json", receipt)
            return receipt
        except BaseException as initial:
            if mutated:
                # The gateway may still point at the canary. A failed rollback
                # must preserve that last viable reader and its PID/source.
                cleanup_safe = False
                try:
                    self.restore()
                    cleanup_safe = True
                except BaseException as rollback_error:
                    recovery = {"utc": datetime.now(timezone.utc).isoformat(), "recovery_needed": True,
                                "git": self.meta["git"], "previous_git": self.meta["base"],
                                "error_type": type(rollback_error).__name__, "canary_retained": shadow,
                                "activation_error": str(initial) if isinstance(initial, ValidationError) else type(initial).__name__,
                                "rollback_error": str(rollback_error) if isinstance(rollback_error, ValidationError) else type(rollback_error).__name__,
                                "canary_source": str(self.canary), "canary_pidfile": self.pidfile,
                                "canary_port": 18002, "candidate_release": self.meta["release"],
                                "previous_release": self.meta["previous_release"], "backup": str(self.save)}
                    json_put(self.folder / "rollback-failed.json", recovery)
                    json_put(self.folder / "recovery-needed.json", recovery)
                    raise ValidationError("Activation failed and app rollback failed; preserved work directory requires recovery") from initial
            raise
        finally:
            if shadow and cleanup_safe:
                self.stop_canary()
                self.remove_canary()

    def restore(self):
        prepared = self.prepared()
        current = self.backend_files()
        require(set(current) <= set(prepared["backend_before"]) | set(self.meta["backend_files"]), "Unknown runtime files block rollback")
        for name in set(prepared["backend_before"]) | set(self.meta["backend_files"]):
            allowed = {prepared["backend_before"].get(name), self.meta["backend_files"].get(name)}
            require(current.get(name) in allowed, "Altered runtime file blocks rollback: " + name)
        require(digest(self.overlay) == prepared["snapshots"]["config.js"], "Public config changed; refusing rollback")
        require(digest(self.gateway) in {prepared["snapshots"]["gateway.conf"], prepared["gateway_final"], prepared["gateway_handoff"]},
                "Unknown gateway blocks rollback")
        # Preflight every build file before any write. A foreign asset is never deleted.
        after = validate_build(self.stage / "build", self.meta["release"])
        for index, root in enumerate(self.build_roots()):
            before = json.loads((self.save / str(index) / MANIFEST).read_bytes())
            actual = {p.relative_to(root).as_posix(): digest(checked_path(p))
                      for p in root.rglob("*") if p.is_file() and p.name != MANIFEST}
            require(set(actual) <= set(before["files"]) | set(after["files"]), "Unknown build files block rollback")
            for name in set(before["files"]) | set(after["files"]):
                checked_path(root / name)
                require(actual.get(name) in {before["files"].get(name), after["files"].get(name)}, "Altered build file blocks rollback")
        for index, root in enumerate(self.build_roots()):
            for name in prepared["build_changes"]:
                backup = self.save / str(index) / name
                if backup.is_file():
                    put(root / name, backup.read_bytes())
                elif (root / name).exists():
                    checked_path(root / name).unlink()
            put(root / MANIFEST, (self.save / str(index) / MANIFEST).read_bytes())
            validate_build(root, self.meta["previous_release"])
        for name, change in self.meta["backend_changes"].items():
            backup = self.save / name
            if change["before"] is not None:
                put(self.code / name, backup.read_bytes())
            elif (self.code / name).exists():
                checked_path(self.code / name).unlink()
        self.reload_worker(self.meta["previous_release"], recovery=True)
        self.write_gateway((self.save / "gateway.conf").read_bytes())
        self.retry(lambda: self.verify_public(self.meta["previous_release"]) is None, label="restored HTTPS verification")
        self.verify_backend(prepared["backend_before"], allow_lf=False)
        for key, path in (("release.json", self.marker), ("edge.json", self.edge)):
            if prepared["snapshots"][key] is not None:
                put(path, (self.save / key).read_bytes(), 0o600)
            elif path.exists():
                checked_path(path).unlink()
        result = {"utc": datetime.now(timezone.utc).isoformat(), "restored_git": self.meta["base"],
                  "restored_release": self.meta["previous_release"], "backup": str(self.save),
                  "release_marker_present": prepared["snapshots"]["release.json"] is not None,
                  "health": self.health(), "database_media_commands": False}
        json_put(self.folder / "rollback.json", result)
        return result

    def rollback(self):
        self.topology()
        require((self.folder / "activation-started.json").is_file(), "Release was never activated")
        if self.marker.is_file():
            require(json.loads(self.marker.read_bytes()).get("git") in (self.meta["git"], self.meta["base"]),
                    "Rollback cannot replace another active release")
        result = self.restore()
        self.stop_canary()
        self.remove_canary()
        return result

    def state(self):
        self.topology()
        prepared = self.prepared()
        receipt = json.loads((self.folder / "receipt.json").read_bytes())
        active = json.loads(self.marker.read_bytes())
        require(active.get("git") == self.meta["git"] and active.get("frontend_release") == self.meta["release"], "Active marker mismatch")
        require(digest(self.gateway) == prepared["gateway_final"], "Active gateway changed")
        for root in self.build_roots():
            validate_build(root, self.meta["release"])
        self.verify_backend(self.meta["backend_files"])
        self.verify_public(self.meta["release"])
        receipt.update(checked_utc=datetime.now(timezone.utc).isoformat(), health=self.health())
        return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--public-url", required=True)
    parser.add_argument("--metadata", type=Path)
    parser.add_argument("--base-git")
    parser.add_argument("mode", choices=("inventory", "prepare", "activate", "state", "rollback"))
    args = parser.parse_args(argv)
    require(args.mode == "inventory" or args.metadata is not None, "Metadata is required for switching")
    meta = json.loads(checked_path(args.metadata).read_bytes()) if args.metadata else None
    switch = Switch(meta, args.site, args.work_dir, args.public_url, args.base_git, args.metadata)
    # Share the proven edge lock with manual releases; fail fast on concurrent work.
    import fcntl
    lockfile = Path("/run/humorpedia-domain-edge.lock")
    with lockfile.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValidationError("Another release/edge operation is active") from error
        print(json.dumps(getattr(switch, args.mode)(), indent=2))


if __name__ == "__main__":
    main()
