"""Private, verified, short-lived recovery points on the production host."""
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
from urllib.parse import quote

from daily_release import MSK, private_directory, private_json, validate_backup_attestation
from server_content import PRODUCTION, canonical, require, sha, write_new

PARTS = ("media", "private-builder", "private-packages", ".env", "gateway", "compose.yml",
         "ops/compose.yml", "ops/app.env", "ops/release.json", "code/backend", "build")
FILES = ("mongodb.archive.gz", "files.tar")
ROOT_NAME = "verified-recovery-points"
RESERVE = 3 * 1024**3


def digest(path):
    require(path.is_file() and not path.is_symlink(), "Invalid backup file")
    with path.open("rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest()


def editorial_hash(site):
    program = """import asyncio,json
from utils.database import get_db
async def snapshot():
    db = await get_db()
    if db.name != 'humorpedia':
        raise ValueError('Not production')
    result = await db.command({'dbHash':1,'collections':['people','teams','news','articles',
        'kvn','shows','quizzes','seasons','memberships','participations','games','media','tags']})
    if not {'people','teams','news','seasons'} <= set(result['collections']):
        raise ValueError('Incomplete snapshot')
    print(json.dumps(result['collections'],sort_keys=True))
asyncio.run(snapshot())
"""
    raw = subprocess.run(["docker","compose","exec","-T","-w","/release/backend","backend","python","-B","-"],
                         cwd=site,input=program.encode(),check=True,capture_output=True,timeout=120)
    return sha(canonical(json.loads(raw.stdout.splitlines()[-1])))


def db_backup(site, path):
    # Password is only passed on stdin, never in the process list, archive metadata or logs.
    env = dict(line.split("=", 1) for line in (site/".env").read_text().splitlines()
               if "=" in line and not line.startswith("#"))
    user = quote(env["MONGO_INITDB_ROOT_USERNAME"],safe="")
    config = ("uri: " + json.dumps("mongodb://"+user+"@127.0.0.1:27017/?authSource=admin")
              + "\npassword: " + json.dumps(env["MONGO_INITDB_ROOT_PASSWORD"]) + "\n").encode()
    base = ["docker","compose","exec","-T","mongodb"]
    with path.open("xb") as archive:
        subprocess.run([*base,"mongodump","--config=/dev/stdin","--archive","--gzip",
                        "--numParallelCollections=1"], check=True, cwd=site, input=config,
                       stdout=archive, stderr=subprocess.DEVNULL, timeout=900)
    with gzip.open(path) as data:
        require(data.read(4) == b"\x6d\xe2\x99\x81", "Wrong MongoDB archive magic")
        while data.read(1024*1024):
            pass
    require(path.stat().st_size > 1024, "Empty MongoDB backup")
    # A dry run reads the namespace metadata. It cannot write to production.
    cmd = [*base, "sh", "-ec", 'IFS= read -r first; IFS= read -r second; '
           'mongorestore --dryRun --verbose --gzip --archive --config=/dev/fd/3 3<<EOF\n'
           '$first\n$second\nEOF']
    proc = subprocess.run(cmd, cwd=site, input=config+path.read_bytes(), capture_output=True, timeout=300)
    diagnostic = proc.stdout + proc.stderr
    require(proc.returncode == 0 and all(b"humorpedia."+name in diagnostic for name in
            (b"news",b"people",b"teams")), "Cannot parse MongoDB backup")


def files_backup(site, archive):
    require((site/"media/uploads").is_dir() and (site/".env").is_file()
            and (site/"ops/release.json").is_file(), "Missing site data")
    def safe(item):
        require(item.isfile() or item.isdir() or item.issym() or item.islnk(),
                "Unsupported recovery file")
        return item
    with tarfile.open(archive, "x") as tar:
        for name in PARTS:
            path = site / name
            if path.exists():
                tar.add(path, arcname=name, recursive=True, filter=safe)
    with tarfile.open(archive) as tar:
        count = 0
        for item in tar:
            if item.isfile():
                with tar.extractfile(item) as member:
                    require(hashlib.file_digest(member,"sha256").hexdigest() == digest(site/item.name),
                            "File changed during recovery point capture")
                count += 1
        require(count > 0, "Empty site recovery point")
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
    with tempfile.TemporaryDirectory(dir=root,prefix=".capture-") as td:
        folder = Path(td)
        before = editorial_hash(site)
        db_backup(site,folder/FILES[0])
        count = files_backup(site,folder/FILES[1])
        require(before == editorial_hash(site), "Editorial data changed while backing up")
        for name in FILES:
            with (folder/name).open("rb") as f:
                os.fsync(f.fileno())
        write_new(folder/"manifest.json",canonical({
            "schema":"vps-recovery-1","git":active,"file_count":count,"editorial_sha256":before,
            "files":{n:digest(folder/n) for n in FILES}}))
        finished = datetime.now(timezone.utc)
        write_new(folder/"receipt.json",canonical({"schema":1,"status":"verified",
            "date_msk":date,"finished_utc":finished.isoformat(),"git":active,
            "manifest_sha256":digest(folder/"manifest.json")}))
        result = verify(folder,site,datetime.now(timezone.utc))
        folder.rename(final)
    rotate(root)
    return result
