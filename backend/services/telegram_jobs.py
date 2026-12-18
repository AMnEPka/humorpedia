"""Private handoff to the owner's desktop. This command never publishes or reads a bot token."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
import secrets
import sys

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from services import telegram_editorial as editor
from services.editorial_imports import now_iso
from utils.auth import EDITOR_ROLES, is_active_staff
from utils.database import get_db, close_db

SOURCES = ("zhaba", "24smi", "vokrugtv")
SETTINGS = "telegram-news-owner-v1"


async def authorized(db, actor):
    staff = await db.users.find_one({"_id": actor}, {"role": 1, "active": 1, "banned": 1})
    return is_active_staff(staff) and staff["role"] in EDITOR_ROLES


def later(seconds):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


def candidates(since):
    return {"kind": "news", "status": "pending", "source_id": {"$in": list(SOURCES)},
            "created_at": {"$gte": since}, "target_id": None}


async def take(db, owner):
    queue = db.telegram_news_jobs
    query = {**candidates(owner["since"]), "telegram_draft": {"$ne": True}, "revision": 1}
    async for item in db.editorial_imports.find(query).sort([("created_at", 1), ("_id", 1)]):
        key = item["_id"]
        if await db.news.find_one({"import_source_url": item["source"]["url"]}, {"_id": 1}):
            continue
        # Upsert only the unique identity. Reclaim a lost claim after a desktop crash.
        try:
            await queue.update_one({"_id": key}, {"$setOnInsert": {
                "state": "waiting", "attempts": 0, "next": now_iso()}}, upsert=True)
        except DuplicateKeyError:
            continue
        lease = secrets.token_hex(16)
        row = await queue.find_one_and_update({
            "_id": key, "state": {"$in": ["waiting", "claimed", "error"]},
            "next": {"$lte": now_iso()}},
            {"$set": {"lease": lease, "state": "claimed", "next": later(1200)},
             "$inc": {"attempts": 1}}, return_document=ReturnDocument.AFTER)
        if row:
            # Only text from the public source goes to the writer. No DB keys or URLs.
            return {"id": key, "lease": lease, "source": {
                "source": item["source_id"], "title": str(item["source"]["title"])[:500],
                "body": editor.source_text(item)[:12000],
                "published_at": str(item["source"].get("published_at") or "")[:42]}}
    return None


async def work(db, request):
    owner = await db.telegram_news_state.find_one({"_id": SETTINGS})
    if not owner or not await authorized(db, owner["actor"]):
        return {"status": "unavailable"}
    if request.get("action") == "claim":
        job = await take(db, owner)
        return {"status": "claimed", "job": job} if job else {"status": "empty"}
    key, lease = request["id"], request["lease"]
    if not isinstance(key, str) or not isinstance(lease, str):
        raise ValueError("Invalid job")
    claim = {"_id": key, "state": "claimed", "lease": lease, "next": {"$gt": now_iso()}}
    job = await db.telegram_news_jobs.find_one(claim, {"attempts": 1})
    if not job:
        return {"status": "expired"}
    item = await db.editorial_imports.find_one({**candidates(owner["since"]), "_id": key})
    action = request.get("action")
    if not item or item["revision"] != 1 or item.get("telegram_draft"):
        outcome = "superseded"
    elif action == "draft":
        await editor.save_draft(db, key, 1, request["title"], request["body"], owner["actor"])
        outcome = "ready"
    elif action == "skip":
        # Not a news story according to the model. It remains in the web editor's queue.
        outcome = "skipped"
    elif action == "error":
        outcome = "paused" if job.get("attempts", 0) >= 4 else "error"
    else:
        raise ValueError("Unsupported writer action")
    await db.telegram_news_jobs.update_one(claim, {
        "$set": {"state": outcome, "next": later(600), "finished_at": now_iso()},
        "$unset": {"lease": ""}})
    return {"status": outcome}


async def main():
    try:
        db = await get_db()
        if db.name != "humorpedia":
            raise ValueError("Wrong deployment")
        result = await work(db, json.loads(sys.stdin.buffer.read(32768)))
        print("NEWS_JOB:" + json.dumps(result, ensure_ascii=False))
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(main())
