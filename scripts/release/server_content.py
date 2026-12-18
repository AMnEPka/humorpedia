"""Local-only transport of explicit, immutable editorial changes. Never copy a DB."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

from daily_release import private_directory, private_json, valid_digest
from daily_publish import STAGE_SITE

PRODUCTION = Path("/opt/humorpedia")
LIMIT = 32 * 1024 * 1024
IMAGE = re.compile(r"/uploads/editorial/([0-9a-f]{64})\.(?:png|webp|jpe?g)")


def require(ok, text):
    if not ok:
        raise ValueError(text)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write_new(path, data, mode=0o600):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            os.fchmod(fd, mode)
            out.write(data)
            out.flush()
            os.fsync(fd)
        try:
            os.link(tmp, path)
        except FileExistsError:
            require(not path.is_symlink() and path.is_file() and path.read_bytes() == data,
                    "Immutable file already exists with different bytes")
    finally:
        Path(tmp).unlink(missing_ok=True)


def media_map(package):
    files = {}
    require(isinstance(package.get("media"), list), "Expected media list")
    for row in package["media"]:
        m = IMAGE.fullmatch(row["href"])
        require(m and m[1] == row["sha256"] and type(row["size"]) is int
                and 0 < row["size"] <= 8 * 1024 * 1024, "Bad attachment")
        name = row["href"].split("/")[-1]
        require(name not in files, "Repeated attachment")
        files[name] = row
    return files


def receive(work, envelope):
    """Called under daily.lock through the existing pinned SSH transport only."""
    package = envelope["package"]
    ident = str(uuid.UUID(package["id"]))
    require(package["id"] == ident and package["target_db"] == "humorpedia", "Wrong identity")
    require(valid_digest(envelope["commit"], 40), "Missing tested commit")
    require(set(envelope) == {"commit", "package", "files"}, "Invalid delivery fields")
    require(len(canonical(envelope)) <= LIMIT, "Package too large")
    files = media_map(package)
    require(set(files) == set(envelope["files"]), "Missing or surplus files")
    for name, info in files.items():
        content = base64.b64decode(envelope["files"][name], validate=True)
        require(len(content) == info["size"] and sha(content) == info["sha256"], "Media mismatch")
    for name in ("pending", "completed"):
        folder = work / name
        folder.mkdir(mode=0o700, exist_ok=True)
        private_directory(folder)
    path = work / "pending" / (ident + ".json")
    done = work / "completed" / path.name
    raw = canonical(envelope)
    if done.exists():
        require(private_json(done)["sha256"] == sha(raw), "Package ID already applied")
        return "already-verified"
    write_new(path, raw)
    return "queued"


def check_batch(work, contains):
    pending = work / "pending"
    if not pending.exists():
        return []
    private_directory(pending)
    private_directory(work / "completed")
    batch = []
    occupied = set()
    for path in sorted(pending.glob("*.json")):
        row = private_json(path)
        package = row["package"]
        require(path.stem == str(uuid.UUID(package["id"])), "Package filename mismatch")
        require(contains(row["commit"]), "An editorial package requires a different Git commit")
        for change in package["changes"]:
            for key in ("id", "slug"):
                token = (change["collection"], key, canonical(change[key]))
                require(token not in occupied, "Conflicting pending documents; consolidate changes")
                occupied.add(token)
        batch.append((path, row))
    return batch


def execute(site, package, phase):
    require(site in (Path(STAGE_SITE), PRODUCTION), "Unknown site")
    test = site == Path(STAGE_SITE)
    require(phase in (("verify",) if test else ("plan", "apply", "verify")), "Wrong operation")
    expected = "hp_release_test_20261207_r2" if test else "humorpedia"
    require(package["target_db"] == "humorpedia", "Target must be production")
    if test:
        package = {**package, "target_db":expected}
    source = Path(__file__).with_name("editorial_queue.py").read_text(encoding="utf8")
    # No program text, arguments or Mongo filters are accepted from the payload.
    driver = """
import asyncio, json
from utils.database import get_db
async def dispatch():
    db = await get_db()
    if db.name != EXPECTED_DB:
        raise ValueError("Database identity changed")
    response = await run(db, INPUT_PACKAGE, MODE)
    print("EDITORIAL:" + json.dumps({"status":response["status"]}))
asyncio.run(dispatch())
"""
    payload = source + "\nINPUT_PACKAGE, MODE, EXPECTED_DB=" + repr((package, phase, expected)) + "\n" + driver
    call = subprocess.run(["docker", "compose", "exec", "-T", "-w", "/release/backend",
                           "backend", "python", "-B", "-"], cwd=site, input=payload.encode(),
                          capture_output=True, timeout=None if phase=="apply" else 180)
    if call.returncode:
        raise ValueError("Editorial " + phase + " failed; inspect package " + package["id"])
    results = [json.loads(x[10:]) for x in call.stdout.splitlines() if x.startswith(b"EDITORIAL:")]
    require(len(results) == 1 and results[0]["status"] in {"plan": ("ready", "verified"),
            "verify": ("verified",), "apply": ("applied", "verified")}[phase], "No editorial receipt")


def preflight(site, batch):
    for _, row in batch:
        for name, info in media_map(row["package"]).items():
            raw = base64.b64decode(row["files"][name], validate=True)
            require(len(raw) == info["size"] and sha(raw) == info["sha256"], "Bad media digest")
            root = site / "media/uploads/editorial"
            require(root.parent.resolve(strict=True) == root.parent and not root.is_symlink(), "Bad uploads root")
            root.mkdir(mode=0o755, exist_ok=True)
            os.chmod(root, 0o755)
            write_new(root / name, raw, 0o644)
        execute(site, row["package"], "plan")


def apply_batch(site, work, batch):
    for path, row in batch:
        package = row["package"]
        # If the host loses its exec connection, a live writer can outlast the caller.
        marker = work / "editorial-writer.json"
        require(not marker.exists(), "Check the previous database writer before retrying")
        write_new(marker, canonical({"id":package["id"],"sha256":sha(canonical(row))}))
        execute(site, package, "apply")
        marker.unlink()
        execute(site, package, "verify")
        done = work / "completed" / path.name
        write_new(done, canonical({"sha256": sha(canonical(row)), "commit": row["commit"],
                                    "id": package["id"], "status": "verified"}))
        require(private_json(path) == row, "Package changed during apply")
        path.unlink()
