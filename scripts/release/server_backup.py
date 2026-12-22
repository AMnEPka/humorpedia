"""Private, verified, short-lived recovery points on the production host."""
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
import time
import subprocess
import tarfile
import tempfile
from urllib.parse import quote

from backup_consistency import (ASYNC_SNAPSHOT_PROGRAM, compare_snapshots, fingerprint,
                                safe_change_summary)
from daily_release import MSK, private_directory, private_json, validate_backup_attestation
from server_content import PRODUCTION, canonical, require, write_new

PARTS = ("media", "private-builder", "private-packages", ".env", "gateway", "compose.yml",
         "ops/compose.yml", "ops/app.env", "ops/release.json", "code/backend", "build")
FILES = ("mongodb.archive.gz", "files.tar")
ROOT_NAME = "verified-recovery-points"
RESERVE = 3 * 1024**3
CAPTURE_ATTEMPTS = 3
RETRY_DELAY = 5
CAPTURE_TIMEOUT = 30 * 60
COLLECTIONS = ('people', 'teams', 'news', 'articles', 'kvn', 'shows', 'quizzes',
               'seasons', 'memberships', 'participations', 'games', 'media', 'tags')
REQUIRED_COLLECTIONS = {'people', 'teams', 'news', 'seasons'}


class UnstableCapture(RuntimeError):
    """Only a detected live mutation is retried; archive/permission errors fail closed."""


def remaining(deadline, maximum):
    if deadline is None:
        return maximum
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError('Recovery point capture deadline exceeded')
    return min(maximum, seconds)


def digest(path):
    require(path.is_file() and not path.is_symlink(), "Invalid backup file")
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def editorial_snapshot(site, deadline=None):
    program = ('DATABASE_NAME="humorpedia"\nCOLLECTION_NAMES=' + repr(COLLECTIONS)
               + '\nREQUIRED_COLLECTIONS=' + repr(REQUIRED_COLLECTIONS)
               + '\n' + ASYNC_SNAPSHOT_PROGRAM)
    raw = subprocess.run(["docker", "compose", "exec", "-T", "-w", "/release/backend",
                          "backend", "python", "-B", "-"],
                         cwd=site, input=program.encode(), check=True, capture_output=True,
                         timeout=remaining(deadline, 180))
    return json.loads(raw.stdout.splitlines()[-1])


def editorial_hash(site):
    return fingerprint(editorial_snapshot(site))


def unchanged(before, after):
    changes = compare_snapshots(before, after)
    if changes:
        raise UnstableCapture('Editorial data changed while backing up: ' + safe_change_summary(changes))


def db_config(site):
    # Password is only passed on stdin, never in the process list, archive metadata or logs.
    env = dict(line.split("=", 1) for line in (site/".env").read_text().splitlines()
               if "=" in line and not line.startswith("#"))
    user = quote(env["MONGO_INITDB_ROOT_USERNAME"],safe="")
    config = ("uri: " + json.dumps("mongodb://"+user+"@127.0.0.1:27017/?authSource=admin")
              + "\npassword: " + json.dumps(env["MONGO_INITDB_ROOT_PASSWORD"]) + "\n").encode()
    return config


def db_backup(site, path, *, validate=True, deadline=None):
    config = db_config(site)
    base = ["docker","compose","exec","-T","mongodb"]
    with path.open("xb") as archive:
        subprocess.run([*base,"mongodump","--config=/dev/stdin","--archive","--gzip",
                        "--numParallelCollections=1"], check=True, cwd=site, input=config,
                       stdout=archive, stderr=subprocess.DEVNULL, timeout=remaining(deadline, 900))
    if validate:
        verify_db_backup(site, path, config=config, deadline=deadline)
    return config


def verify_db_backup(site, path, *, config=None, deadline=None):
    if config is None:
        config = db_config(site)
    base = ["docker", "compose", "exec", "-T", "mongodb"]
    with gzip.open(path) as data:
        require(data.read(4) == b"\x6d\xe2\x99\x81", "Wrong MongoDB archive magic")
        while data.read(1024*1024):
            remaining(deadline, 1)
    require(path.stat().st_size > 1024, "Empty MongoDB backup")
    # A dry run reads the namespace metadata. It cannot write to production.
    cmd = [*base, "sh", "-ec", 'IFS= read -r first; IFS= read -r second; '
           'mongorestore --dryRun --verbose --gzip --archive --config=/dev/fd/3 3<<EOF\n'
           '$first\n$second\nEOF']
    proc = subprocess.run(cmd, cwd=site, input=config+path.read_bytes(), capture_output=True, timeout=remaining(deadline, 300))
    diagnostic = proc.stdout + proc.stderr
    require(proc.returncode == 0 and all(b"humorpedia."+name in diagnostic for name in
            (b"news",b"people",b"teams")), "Cannot parse MongoDB backup")


def file_inventory(site, deadline=None):
    """Include additions/removals, metadata and link targets without rereading file contents."""
    result = {}
    def signature(path):
        item = path.lstat()
        return (item.st_mode, item.st_uid, item.st_gid, item.st_size, item.st_mtime_ns,
                item.st_ctime_ns, item.st_ino, item.st_dev, item.st_nlink)
    def visit(path, name):
        remaining(deadline, 1)
        before = signature(path)
        mode = before[0]
        if stat.S_ISREG(mode):
            value = None
        elif stat.S_ISLNK(mode):
            value = os.readlink(path)
        elif stat.S_ISDIR(mode):
            value = None
            for child in sorted(path.iterdir()):
                visit(child, name + '/' + child.name)
        else:
            raise ValueError('Unsupported recovery file')
        if before != signature(path):
            raise UnstableCapture('Site files changed during recovery point capture')
        result[name] = (before, value)
    try:
        for name in PARTS:
            path = site/name
            if path.exists() or path.is_symlink():
                visit(path, name)
            else:
                result[name] = None
    except FileNotFoundError:
        raise UnstableCapture('Site files changed during recovery point capture') from None
    return result


def files_backup(site, archive, *, baseline=None, deadline=None):
    if not ((site/"media/uploads").is_dir() and (site/".env").is_file()
            and (site/"ops/release.json").is_file()):
        if baseline is not None:
            raise UnstableCapture('Required site files changed during recovery point capture')
        raise ValueError('Missing site data')
    if baseline is None:
        baseline = file_inventory(site, deadline)
    def safe(item):
        remaining(deadline, 1)
        require(item.isfile() or item.isdir() or item.issym() or item.islnk(),
                "Unsupported recovery file")
        return item
    try:
        with tarfile.open(archive, "x") as tar:
            for name in PARTS:
                path = site/name
                if path.exists() or path.is_symlink():
                    tar.add(path, arcname=name, recursive=True, filter=safe)
        with tarfile.open(archive) as tar:
            count = 0
            for item in tar:
                remaining(deadline, 1)
                if item.isfile():
                    with tar.extractfile(item) as member:
                        if hashlib.file_digest(member, "sha256").hexdigest() != digest(site/item.name):
                            raise UnstableCapture('Site files changed during recovery point capture')
                    count += 1
            require(count > 0, "Empty site recovery point")
        if file_inventory(site, deadline) != baseline:
            raise UnstableCapture('Site files changed during recovery point capture')
    except FileNotFoundError:
        raise UnstableCapture('Site files changed during recovery point capture') from None
    except (OSError, ValueError, tarfile.TarError):
        # Concurrent truncation can surface as a tar error. Only a separately
        # detected live mutation warrants retrying an otherwise fatal error.
        if file_inventory(site, deadline) != baseline:
            raise UnstableCapture('Site files changed during recovery point capture') from None
        raise
    return count


def verify(folder, site, now, previous=None):
    private_directory(folder)
    receipt = private_json(folder/"receipt.json")
    manifest = private_json(folder/"manifest.json")
    require(receipt["manifest_sha256"] == digest(folder/"manifest.json") and
            receipt["git"] == manifest["git"] == (previous or json.loads((site/"ops/release.json").read_bytes())["git"])
            and receipt["status"]=="verified" and manifest["schema"]=="vps-recovery-1"
            and set(manifest["files"])==set(FILES), "Wrong recovery point identity")
    for name, signature in manifest["files"].items():
        require(digest(folder/name)==signature, "Recovery file damaged")
    return validate_backup_attestation({
        **receipt,"receipt_sha256":digest(folder/"receipt.json"),"verified_utc":now.isoformat()}, now)


def rotate(root):
    """Only our complete points. Never follow links or remove unknown files."""
    valid = []
    for path in root.iterdir():
        try:
            date = datetime.strptime(path.name, "%Y-%m-%d")
        except ValueError:
            continue
        private_directory(path)
        if {f.name for f in path.iterdir()} != {*FILES,"receipt.json","manifest.json"}:
            continue
        meta = private_json(path/"manifest.json")
        receipt = private_json(path/"receipt.json")
        if (meta.get("schema")=="vps-recovery-1" and receipt.get("status")=="verified"
                and receipt["date_msk"]==path.name and receipt["manifest_sha256"]==digest(path/"manifest.json")):
            valid.append((date,path))
    for _, path in sorted(valid, reverse=True)[3:]:
        require(all(x.is_file() and not x.is_symlink() for x in path.iterdir()), "Unexpected backup content")
        for name in (*FILES,"manifest.json","receipt.json"):
            (path/name).unlink()
        path.rmdir()


def capture(site, work):
    require(site==PRODUCTION and site.resolve()==PRODUCTION, "Production backup target only")
    now = datetime.now(timezone.utc)
    root = work / ROOT_NAME
    root.mkdir(mode=0o700,exist_ok=True)
    private_directory(root)
    date = now.astimezone(MSK).date().isoformat()
    final = root / date
    if final.exists():
        return verify(final,site,now)
    size = int(subprocess.check_output(["du","--apparent-size","-sb",*[str(site/name)
               for name in PARTS if (site/name).exists()],"-c"],timeout=60).splitlines()[-1].split()[0])
    require(shutil.disk_usage(root).free > size+RESERVE, "Not enough space for backup and rollback")
    active = json.loads((site/"ops/release.json").read_bytes())["git"]
    deadline = time.monotonic() + CAPTURE_TIMEOUT
    for attempt in range(1, CAPTURE_ATTEMPTS + 1):
        try:
            with tempfile.TemporaryDirectory(dir=root, prefix=".capture-") as td:
                folder = Path(td)
                baseline = file_inventory(site, deadline)
                before = editorial_snapshot(site, deadline)
                config = db_backup(site, folder/FILES[0], validate=False, deadline=deadline)
                # Keep the immediate consistency interval around mongodump only.
                unchanged(before, editorial_snapshot(site, deadline))
                verify_db_backup(site, folder/FILES[0], config=config, deadline=deadline)
                count = files_backup(site, folder/FILES[1], baseline=baseline, deadline=deadline)
                # Cross-check Mongo against the files as well as the dump itself.
                unchanged(before, editorial_snapshot(site, deadline))
                if file_inventory(site, deadline) != baseline:
                    raise UnstableCapture('Site files changed during recovery point capture')
                if json.loads((site/"ops/release.json").read_bytes())["git"] != active:
                    raise UnstableCapture('Active release changed during recovery point capture')
                for name in FILES:
                    with (folder/name).open("rb") as f:
                        os.fsync(f.fileno())
                write_new(folder/"manifest.json", canonical({
                    "schema": "vps-recovery-1", "git": active, "file_count": count,
                    "editorial_sha256": fingerprint(before),
                    "files": {n: digest(folder/n) for n in FILES}}))
                finished = datetime.now(timezone.utc)
                write_new(folder/"receipt.json", canonical({"schema": 1, "status": "verified",
                    "date_msk": date, "finished_utc": finished.isoformat(), "git": active,
                    "manifest_sha256": digest(folder/"manifest.json")}))
                result = verify(folder, site, datetime.now(timezone.utc))
                remaining(deadline, 1)
                folder.rename(final)
            break
        except UnstableCapture as error:
            print('Recovery point attempt %d/%d rejected: %s' %
                  (attempt, CAPTURE_ATTEMPTS, error), file=sys.stderr)
            if attempt == CAPTURE_ATTEMPTS:
                raise
            time.sleep(remaining(deadline, RETRY_DELAY))
    rotate(root)
    return result
