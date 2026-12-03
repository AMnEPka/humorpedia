"""Preview quarterfinals labelled as finals, or repair their codes with a backup."""
import argparse
import asyncio
import gzip
from collections import Counter
from pathlib import Path

from bson import BSON

from services.cache import cache_service
from services.competitions import stage_code
from utils.database import close_db, get_db


async def changes(db):
    plan = []
    async for season in db.seasons.find({"page_collection": "kvn"}):
        for index, stage in enumerate(season.get("stages") or []):
            name = stage.get("name")
            if stage_code(name) != "1/4":
                continue
            if stage.get("code") == "final":
                prefix = f"stages.{index}"
                plan.append(("seasons", season, f"{prefix}.code", {f"{prefix}.name": name}))
            for kind, field, match in (
                ("game", "stage_code", {"stage_id": stage["id"], "stage_name": name}),
                ("season", "best_stage_code", {"best_stage_order": stage["order"], "best_stage_name": name}),
            ):
                keys = {"season_id": season["_id"], "kind": kind, **match}
                async for row in db.participations.find({**keys, field: "final"}):
                    plan.append(("participations", row, field, keys))
    return plan


async def run(backup):
    db = await get_db()
    try:
        plan = await changes(db)
        print("Fields to repair:", dict(Counter(field for _, _, field, _ in plan)))
        if not plan or not backup:
            return
        backup.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(backup, "xb") as stream:
            for collection, doc, field, _ in plan:
                stream.write(BSON.encode({"collection": collection, "document": doc, "field": field}))
        try:
            for collection, doc, field, keys in plan:
                result = await db[collection].update_one(
                    {"_id": doc["_id"], **keys, field: "final"}, {"$set": {field: "1/4"}}
                )
                if result.modified_count != 1:
                    raise RuntimeError(f"Concurrent change in {collection}/{doc['_id']}, field {field}.")
        finally:
            await cache_service.invalidate_everywhere(db)
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply-with-backup", type=Path, metavar="NEW_FILE.bson.gz")
    asyncio.run(run(parser.parse_args().apply_with_backup))
