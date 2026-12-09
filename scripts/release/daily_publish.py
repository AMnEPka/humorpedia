"""Verify backup and CI on the workstation and queue the immutable VPS update."""

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import sys
import tarfile
import urllib.parse
import zipfile

from daily_release import MSK, select_run, valid_digest, validate_backup_attestation


REPO = "AMnEPka/humorpedia"
REMOTE = "https://github.com/" + REPO + ".git"
GH_PATH = "repos/" + REPO
MANIFEST = "public-html-release.json"
STAGE_SITE = "/opt/humorpedia-test-20261207"
STAGE_REF = "9306643b271e44843f5e06d607769f51ad4f8f4c"
WORK_DIR = "/var/lib/humorpedia-daily-release"
INSTALL_DIR = "/usr/local/lib/humorpedia-daily-release"

# Changes to these entry points can modify persistent data at startup. They
# need a separately checked release with its own data and image procedure.
STARTUP_FILES = {
    "backend/server.py", "backend/utils/database.py",
    "backend/services/admin_bootstrap.py", "backend/services/competitions.py",
    "backend/services/memberships.py", "backend/services/recommendations.py",
    "backend/services/show_appearances.py",
}


def command(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, check=True, stdout=subprocess.PIPE, timeout=120).stdout


def gh(path):
    return json.loads(command("gh", "api", GH_PATH + path))


def load_from(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.pop(0)
    return module


def backup_attestation(workspace, now):
    backup = load_from(workspace / ".cache/reports/production-vps-20261208/daily_capture.py")
    today = now.astimezone(MSK).date().isoformat()
    daily = backup.DAILY / today
    for path in (backup.ROOT, backup.DAILY, backup.BASE):
        backup.secure(path)
    backup.check_repository_acl()
    with backup.writer_lock():
        receipt_file = backup.secure(daily / "receipt.json")
        manifest_file = backup.secure(daily / "manifest.json")
        receipt = backup.read_json(receipt_file)
        manifest_sha = backup.sha(manifest_file)
        if manifest_sha != receipt["manifest_sha256"]:
            raise ValueError("Backup manifest does not match its verified receipt")
        manifest = backup.read_json(manifest_file)
        if manifest["release"]["git"] != receipt["git"]:
            raise ValueError("Backup release does not match its verified receipt")
        backup.verify_dependencies(manifest, manifest["archive_sha256"])
        verified = datetime.now(timezone.utc)
        value = {
            "schema": 1, "date_msk": receipt["date_msk"], "status": receipt["status"],
            "finished_utc": receipt["finished_utc"], "verified_utc": verified.isoformat(),
            "git": receipt["git"], "receipt_sha256": backup.sha(receipt_file),
            "manifest_sha256": manifest_sha,
        }
        return validate_backup_attestation(value, verified)


class Server:
    def __init__(self, workspace, stage):
        self.site = STAGE_SITE if stage else "/opt/humorpedia"
        self.url = "https://77.105.139.231" if stage else "https://humorpedia.ru"
        self.stage = stage
        transport = (".cache/reports/vps-acceptance-20261207/ops/common.py" if stage else
                     ".cache/reports/production-vps-20261208/deliver.py")
        self.transport = load_from(workspace / transport)

    def run(self, args, data=None):
        quoted = shlex.join(args)
        if self.stage:
            return self.transport.remote(quoted, data)
        try:
            return self.transport.remote(quoted, input=data, capture_output=True, timeout=360).stdout
        except subprocess.CalledProcessError as error:
            lines = error.stderr.decode(errors="replace").splitlines()
            raise RuntimeError(lines[-1] if lines else "VPS command failed") from None

    def inventory(self, use_local_script=False):
        args = [
            "python3", "-" if use_local_script else INSTALL_DIR + "/daily_switch.py",
            "--site", self.site, "--work-dir", WORK_DIR, "--public-url", self.url,
        ]
        if self.stage:
            args.extend(["--base-git", STAGE_REF])
        body = Path(__file__).with_name("daily_switch.py").read_bytes() if use_local_script else None
        return json.loads(self.run([*args, "inventory"], body))


def refresh_main(repo):
    origin = command("git", "remote", "get-url", "origin", cwd=repo).decode().strip()
    if origin != REMOTE:
        raise ValueError("Unexpected release source origin")
    command("git", "fetch", "--no-tags", "origin",
            "+refs/heads/main:refs/remotes/origin/main", cwd=repo)
    target = command("git", "rev-parse", "refs/remotes/origin/main", cwd=repo).decode().strip()
    if not valid_digest(target, 40):
        raise ValueError("Unexpected main object")
    return target


def safe_path(name):
    if (not name or any(piece in ("", ".", "..") for piece in name.split("/"))
            or any(char in name for char in ("\\", ":", "\x00"))):
        raise ValueError("Unsafe archive path: " + name)
    return PurePosixPath(name)


def check_scope(mirror, base, sha):
    command("git", "merge-base", "--is-ancestor", base, sha, cwd=mirror)
    paths = command("git", "diff", "--name-only", "--no-renames", "-z", base, sha, cwd=mirror)
    forbidden = []
    for path in paths.decode().rstrip("\x00").split("\x00"):
        if not path:
            continue
        pieces = safe_path(path).parts
        basename = pieces[-1]
        if (path in STARTUP_FILES or path.startswith(("scripts/vps-test/", "migration/"))
                or any(piece in ("migrations", "migration", "docker") for piece in pieces)
                or re.fullmatch(r"(Dockerfile.*|(?:docker-)?compose[^/]*\.ya?ml|requirements[^/]*\.txt|"
                                r"\.env(?:\..*)?|pyproject\.toml|poetry\.lock|Pipfile(?:\.lock)?)", basename)
                or path.startswith(("frontend/runtime/", "frontend/scripts/runtime-config",
                                    "frontend/tooling/runtime-config", "frontend/public/config.js"))):
            forbidden.append(path)
    if forbidden:
        raise ValueError("Manual release required for: " + ", ".join(forbidden))


def backend_source(mirror, sha):
    tree = command("git", "ls-tree", "-rz", sha, "--", "backend", cwd=mirror)
    expected = {}
    for line in tree.rstrip(b"\x00").split(b"\x00"):
        metadata, name_bytes = line.split(b"\t", 1)
        mode, kind, blob = metadata.decode().split()
        name = name_bytes.decode()
        parts = safe_path(name).parts
        if ("tests" in parts or "__pycache__" in parts or name.endswith((".md", ".pyc"))
                or any(piece == ".env" or piece.startswith(".env.") for piece in parts)):
            continue
        if kind != "blob" or mode not in ("100644", "100755"):
            raise ValueError("Non-regular Git backend file: " + name)
        expected[name] = blob
    requests = "".join(blob + "\n" for blob in expected.values()).encode()
    result = subprocess.run(
        ["git", "cat-file", "--batch"], cwd=mirror, input=requests,
        stdout=subprocess.PIPE, check=True, timeout=120,
    )
    blobs = io.BytesIO(result.stdout)
    contents = {}
    for name, blob in expected.items():
        actual, kind, size = blobs.readline().decode().split()
        if actual != blob or kind != "blob":
            raise ValueError("Git backend blob identity mismatch")
        raw = blobs.read(int(size))
        if len(raw) != int(size) or blobs.read(1) != b"\n":
            raise ValueError("Incomplete Git backend blob")
        contents[name] = raw
    if blobs.read(1):
        raise ValueError("Unexpected Git backend data")
    return contents


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def canonical(files):
    return sha256(json.dumps(files, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


def verified_build(contents):
    manifest = json.loads(contents[MANIFEST])
    hashes = {name: sha256(data) for name, data in contents.items() if name != MANIFEST}
    if (manifest["schema_version"] != 1 or manifest["files"] != hashes
            or manifest["release_id"] != canonical(hashes) or "index.html" not in hashes):
        raise ValueError("Static build manifest does not match exact file bytes")
    return manifest


def ci_build(sha):
    query = urllib.parse.urlencode({"branch": "main", "event": "push", "head_sha": sha})
    run = select_run(gh("/actions/workflows/tests.yml/runs?" + query)["workflow_runs"], sha)
    artifacts = gh(f"/actions/runs/{run['id']}/artifacts?per_page=100")["artifacts"]
    [artifact] = [a for a in artifacts if a["name"] == "frontend-browser-build" and not a["expired"]]
    raw = command("gh", "api", GH_PATH + f"/actions/artifacts/{artifact['id']}/zip")
    digest = sha256(raw)
    if artifact["digest"] != "sha256:" + digest or artifact["workflow_run"]["head_sha"] != sha:
        raise ValueError("CI artifact identity or digest mismatch")
    contents = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            path = str(safe_path(entry.filename))
            if path in contents or (entry.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Duplicate or linked CI artifact path")
            contents[path] = archive.read(entry)
    return contents, {"repository": REPO, "run": run["id"], "head_sha": sha, "conclusion": "success",
                      "artifact_id": artifact["id"], "artifact_zip_sha256": digest}


def previous_build(server):
    raw = server.run(["tar", "-C", server.site + "/build", "-czf", "-", "."])
    contents = {}
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        for entry in archive:
            if entry.isdir():
                continue
            name = str(safe_path(entry.name.removeprefix("./")))
            if name in contents or not entry.isfile():
                raise ValueError("Duplicate or non-regular current build file: " + name)
            contents[name] = archive.extractfile(entry).read()
    return contents


def merged_build(new, old):
    original = verified_build(new)
    previous = verified_build(old)
    # Keep this environment's runtime config even where the gateway serves the
    # build copy. Changes to runtime config are handled in a separate release.
    if "config.js" not in new or "config.js" not in old:
        raise ValueError("Missing runtime config in the current or CI build")
    new["config.js"] = old["config.js"]
    for name in previous["files"]:
        if not name.startswith("assets/"):
            continue
        if name in new and new[name] != old[name]:
            raise ValueError("The candidate would overwrite an immutable asset: " + name)
        new.setdefault(name, old[name])
    files = {name: sha256(data) for name, data in new.items() if name != MANIFEST}
    final = {"schema_version": 1, "release_id": canonical(files), "files": files}
    new[MANIFEST] = (json.dumps(final, sort_keys=True) + "\n").encode()
    return original["release_id"], final["release_id"], previous["release_id"]


def pack_bytes(payload):
    stream = io.BytesIO()
    with (
        gzip.GzipFile(fileobj=stream, mode="wb", mtime=0) as zipped,
        tarfile.open(fileobj=zipped, mode="w") as archive,
    ):
        for name, content in sorted(payload.items()):
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = len(content), 0o644
            archive.addfile(entry, io.BytesIO(content))
    return stream.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--target", choices=("stage", "production"), required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    workspace = args.workspace.resolve(strict=True)
    backup = backup_attestation(workspace, datetime.now(timezone.utc))
    repo = args.repo.resolve(strict=True)
    sha = refresh_main(repo)
    server = Server(workspace, args.target == "stage")
    prod = server if not server.stage else Server(workspace, False)
    production = prod.inventory(use_local_script=server.stage or args.check)
    if not server.stage and production["git"] == sha:
        print("SKIP: main is already active at " + sha)
        return
    check_scope(repo, production["git"], sha)
    active = server.inventory(use_local_script=args.check) if server.stage else production
    contents = backend_source(repo, sha)
    backend_hashes = {name: sha256(data) for name, data in contents.items()}
    baseline = active["backend_files"]
    if server.stage:
        normalized = active["backend_lf_files"]
        baseline = {name: normalized[name] if normalized.get(name) == backend_hashes.get(name)
                    else digest for name, digest in baseline.items()}
    else:
        previous_code = backend_source(repo, active["git"])
        expected = {name: sha256(data) for name, data in previous_code.items()}
        normalized = active["backend_lf_files"]
        if expected.keys() != baseline.keys() or any(
                checksum not in (baseline[name], normalized.get(name)) for name, checksum in expected.items()):
            raise ValueError("The full live backend differs from the expected main baseline")
        baseline = expected
    changes = {name: {"before": baseline.get(name), "after": backend_hashes.get(name)}
               for name in sorted(baseline.keys() | backend_hashes.keys())
               if baseline.get(name) != backend_hashes.get(name)}
    build, provenance = ci_build(sha)
    ci_release, release, previous = merged_build(build, previous_build(server))
    if previous != active["release"]:
        raise ValueError("The live frontend changed while the candidate was being prepared")
    payload = {**contents, **{"build/" + name: data for name, data in build.items()}}
    package = pack_bytes(payload)
    metadata = {
        "schema": 2, "git": sha, "base": active["git"], "ci": provenance,
        "release": release, "ci_release": ci_release, "previous_release": previous,
        "previous_gateway": active["previous_gateway"], "previous_analytics": active["previous_analytics"],
        "baseline_backend_files": baseline, "backend_files": backend_hashes, "backend_changes": changes,
        "package_sha": sha256(package), "package_bytes": len(package),
    }
    queue = {"schema": 1, "git": sha, "run": provenance["run"], "backup": backup,
             "package_sha": metadata["package_sha"]}
    if args.check:
        print(json.dumps({"check": "passed", "target": args.target, "git": sha,
                          "backend_changes": len(changes), "release": release}))
        return
    envelope = json.dumps({"queue": queue, "metadata": metadata}, separators=(",", ":")).encode()
    result = server.run(["python3", INSTALL_DIR + "/daily_receive.py", WORK_DIR],
                        len(envelope).to_bytes(4, "big") + envelope + package)
    print(result.decode().strip())


if __name__ == "__main__":
    main()
