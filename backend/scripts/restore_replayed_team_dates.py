"""Restore the original publication dates of nine teams recreated by the December replay."""
import argparse
import asyncio
import json
import os
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from utils.database import close_db, get_db


PACKAGE = Path(__file__).resolve().parents[1] / "data" / "kvn_replay_publication_dates.json"


def date_change(current, original):
    expected = {key: original[key] for key in ("created_at", "published_at")}
    before = {key: current[key] for key in expected}
    if before == expected:
        return None
    created = datetime.fromisoformat(before["created_at"])
    published = datetime.fromisoformat(before["published_at"])
    # Only a publication timestamp generated at insertion by create_content is eligible.
    if (created <= datetime.fromisoformat(expected["created_at"])
            or not 0 <= (published - created).total_seconds() <= 1):
        raise ValueError(f"Дата публикации менялась отдельно у {original['slug']}")
    return {"_id": original["_id"], "slug": original["slug"], "before": before, "after": expected}


async def run(report, apply):
    if (os.environ.get("HUMORPEDIA_RELEASE_REHEARSAL") != "1"
            or os.environ.get("DB_NAME") != "humorpedia_unified"
            or urlsplit(os.environ.get("MONGO_URL", "")).hostname != "labmongo"):
        raise ValueError("Требуется отдельная база репетиции на labmongo")
    db = await get_db()
    try:
        changes = []
        for item in json.loads(PACKAGE.read_text(encoding="utf-8")):
            identity = {"_id": item["_id"], "slug": item["slug"], "status": "published"}
            current = await db.teams.find_one(identity, {"created_at": 1, "published_at": 1})
            if not current:
                raise ValueError(f"Отсутствует опубликованная карточка {item['slug']}")
            change = date_change(current, item)
            if change:
                changes.append(change)
        with report.open("x", encoding="utf-8") as out:
            json.dump({"teams_changed": len(changes), "changes": changes}, out, ensure_ascii=False, indent=2)
        if apply:
            for row in changes:
                guard = {"_id": row["_id"], "slug": row["slug"], "status": "published", **row["before"]}
                updated = await db.teams.update_one(guard, {"$set": row["after"]})
                if updated.matched_count != 1:
                    raise ValueError(f"Конкурентное изменение у {row['slug']}")
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.report, args.apply))
