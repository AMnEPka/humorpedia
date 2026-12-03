"""Read-only VPS post-smoke audit against the exported source fingerprints."""
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, "/app")
from bson.json_util import CANONICAL_JSON_OPTIONS, dumps
from pymongo import MongoClient
from utils.database import _build_mongo_url_from_parts

assert os.environ.get("ENVIRONMENT") == "production" and os.environ.get("MONGO_HOST") == "mongodb"
expected = json.loads(Path("/snapshot/before.json").read_text())
actual = {}
with MongoClient(_build_mongo_url_from_parts(), serverSelectionTimeoutMS=10000, maxPoolSize=2) as client:
    db = client[os.environ["DB_NAME"]]
    for name in sorted(db.list_collection_names()):
        if name.startswith("system."):
            continue
        digest, count = hashlib.sha256(), 0
        for document in db[name].find().sort("_id", 1).batch_size(200):
            digest.update(dumps(document, json_options=CANONICAL_JSON_OPTIONS, sort_keys=True, separators=(",", ":")).encode())
            digest.update(b"\n")
            count += 1
        actual[name] = {"count": count, "sha256": digest.hexdigest()}
    changes = sorted(name for name in set(expected["db"]) | set(actual) if expected["db"].get(name) != actual.get(name))
    # Public detail reads increment views in people/kvn. Exact full-content equality
    # was already verified before app startup; do not claim it after public traffic.
    allowed_runtime_changes = {"site_settings", "cache_meta", "people", "kvn"}
    assert not set(changes) - allowed_runtime_changes, "Unexpected changed collections: " + str(changes)
    assert {key: row["count"] for key, row in expected["db"].items()} == {key: row["count"] for key, row in actual.items()}, "Collection counts changed"
    assert db.site_settings.count_documents({"_id": {"$regex": "^source_import_"}, "enabled": True}) == 0

media = {}
for relative in ("uploads", "images", "media/imported/images"):
    base = Path("/app") / relative
    assert base.is_dir(), "Missing media root: " + relative
    for directory, dirs, files in os.walk(base, followlinks=False):
        for name in dirs + files:
            file = Path(directory) / name
            assert not file.is_symlink(), "Unexpected media symlink"
            if file.is_file():
                with file.open("rb") as source:
                    digest = hashlib.file_digest(source, "sha256").hexdigest()
                media[str(file.relative_to("/app"))] = {"bytes": file.stat().st_size, "sha256": digest}
assert media == expected["media"], "Media fingerprint or file set mismatch"
print(json.dumps({"collectionCountsMatchSource": True, "collections": len(actual), "documents": sum(row["count"] for row in actual.values()), "runtimeChangedCollectionsNotFieldCompared": changes, "queuesAndOriginalUsersHashesMatch": True, "mediaFiles": len(media), "allMediaHashesMatch": True}, sort_keys=True))
