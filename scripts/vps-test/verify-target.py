"""Read-only comparison before any target scheduler setting is changed.

Run only in a one-off production backend image, with /snapshot mounted read-only.
Does not import the ASGI application, create indexes, or start background tasks.
"""
import hashlib
import json
import os
import stat
import sys
from pathlib import Path

from bson.json_util import CANONICAL_JSON_OPTIONS, dumps
from pymongo import MongoClient

sys.path.insert(0, "/app")
from utils.database import _build_mongo_url_from_parts


def main():
    if os.geteuid() != 0 or os.environ.get("ENVIRONMENT") != "production":
        raise SystemExit("Expected a root one-off production container")
    if os.environ.get("MONGO_HOST") != "mongodb":
        raise SystemExit("Unexpected target MongoDB host")
    root = Path("/snapshot")
    if (root / ".incomplete").exists():
        raise SystemExit("Export is incomplete")
    manifest = json.loads((root / "manifest.json").read_text())
    if manifest.get("stable") is not True:
        raise SystemExit("Source fingerprints did not match")
    expected = json.loads((root / "before.json").read_text())
    actual = {"db": {}, "media": {}}

    with MongoClient(
        os.environ.get("MONGO_URL") or _build_mongo_url_from_parts(),
        serverSelectionTimeoutMS=10000,
        maxPoolSize=2,
    ) as client:
        database = client[os.environ.get("DB_NAME", "humorpedia")]
        for name in sorted(database.list_collection_names()):
            if name.startswith("system."):
                continue
            digest, count = hashlib.sha256(), 0
            for document in database[name].find().sort("_id", 1).batch_size(200):
                digest.update(
                    dumps(
                        document,
                        json_options=CANONICAL_JSON_OPTIONS,
                        sort_keys=True,
                        separators=(",", ":"),
                    ).encode()
                )
                digest.update(b"\n")
                count += 1
            actual["db"][name] = {"count": count, "sha256": digest.hexdigest()}

    for relative in ("uploads", "images", "media/imported/images"):
        base = Path("/app") / relative
        if not base.is_dir():
            raise SystemExit("Missing target media root: " + relative)
        for directory, dirs, files in os.walk(base, followlinks=False):
            for name in sorted(dirs + files):
                path = Path(directory) / name
                mode = path.lstat().st_mode
                key = str(path.relative_to("/app"))
                if stat.S_ISLNK(mode) or not (
                    stat.S_ISDIR(mode) or stat.S_ISREG(mode)
                ):
                    raise SystemExit("Unsupported target media entry: " + key)
                if stat.S_ISREG(mode):
                    digest = hashlib.sha256()
                    with path.open("rb") as source:
                        for chunk in iter(lambda: source.read(1024 * 1024), b""):
                            digest.update(chunk)
                    actual["media"][key] = {
                        "bytes": path.stat().st_size,
                        "sha256": digest.hexdigest(),
                    }

    differences = {
        section: sorted(
            key
            for key in set(expected[section]) | set(actual[section])
            if expected[section].get(key) != actual[section].get(key)
        )
        for section in ("db", "media")
    }
    if any(differences.values()):
        print(json.dumps({"matchesSource": False, "differences": differences}))
        raise SystemExit(1)
    print(
        json.dumps(
            {
                "matchesSource": True,
                "collections": len(actual["db"]),
                "documents": sum(item["count"] for item in actual["db"].values()),
                "mediaFiles": len(actual["media"]),
            }
        )
    )


if __name__ == "__main__":
    main()
