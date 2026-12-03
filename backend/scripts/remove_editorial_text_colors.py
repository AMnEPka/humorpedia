"""Preview existing editorial foreground colors, or remove them with a BSON backup."""
import argparse
import asyncio
import gzip
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from bson import BSON

from services.cache import cache_service
from services.editorial_colors import EDITORIAL_FIELDS, clean_editorial_fields
from utils.database import close_db, get_db


COLLECTIONS = (
    "seasons", "kvn", "participations", "tournaments", "people", "teams", "shows",
    "articles", "news", "quizzes", "wiki", "sections", "cities", "polls", "templates",
)


async def preview(db):
    plan = []
    for name in COLLECTIONS:
        projection = dict.fromkeys(EDITORIAL_FIELDS | {"slug", "updated_at"}, 1)
        async for doc in db[name].find({}, projection):
            cleaned = clean_editorial_fields(doc)
            after = {k: v for k, v in cleaned.items() if doc[k] != v}
            if after:
                before = {k: doc[k] for k in after}
                plan.append((name, doc["_id"], doc.get("slug"), doc.get("updated_at"), before, after))
    return plan


async def run(backup):
    db = await get_db()
    try:
        plan = await preview(db)
        print("Documents:", len(plan), dict(Counter(row[0] for row in plan)))
        print("Seasons:", ", ".join(sorted(row[2] for row in plan if row[0] == "seasons")))
        if not backup or not plan:
            return
        backup.parent.mkdir(exist_ok=True, parents=True)
        with gzip.open(backup, "xb") as out:
            for name, key, slug, updated, before, after in plan:
                out.write(BSON.encode({"collection": name, "_id": key, "slug": slug, "updated_at": updated,
                                       "before": before, "after": after}))
        try:
            for name, key, slug, _, before, after in plan:
                fields = {**after, "updated_at": datetime.now(timezone.utc).isoformat()}
                result = await db[name].update_one({"_id": key, **before}, {"$set": fields})
                if result.matched_count != 1:
                    raise RuntimeError(f"Concurrent content edit in {name}/{slug or key}. Re-run preview.")
        finally:
            await cache_service.invalidate_everywhere(db)
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply-with-backup", type=Path, metavar="NEW_FILE.bson.gz")
    args = parser.parse_args()
    asyncio.run(run(args.apply_with_backup))
