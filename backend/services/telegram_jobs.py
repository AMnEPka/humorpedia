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
MAX_REQUEST = 512 * 1024
SKIP_CATEGORIES = frozenset({"ad", "giveaway", "meme", "joke", "no_comedy"})


async def authorized(db, actor):
    staff = await db.users.find_one({"_id": actor}, {"role": 1, "active": 1, "banned": 1})
    return is_active_staff(staff) and staff["role"] in EDITOR_ROLES


def later(seconds):
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


def candidates(since):
    return {"kind": "news", "status": "pending", "source_id": {"$in": list(SOURCES)},
            "created_at": {"$gte": since}, "target_id": None, "telegram_digest_parent": {"$ne": True}}


async def take(db, owner):
    queue = db.telegram_news_jobs
    # Resume a frozen manifest locally after interruption, without asking the model again.
    from services import telegram_digest
    async for unfinished in queue.find({'state': {'$in': ['waiting', 'claimed', 'error']}, 'next': {'$lte': now_iso()}}):
        parent = await db.editorial_imports.find_one({
            '_id': unfinished['_id'], 'telegram_digest_parent': True, 'status': 'digest',
            'kind': 'news', 'source_id': 'zhaba', 'target_id': None, 'created_at': {'$gte': owner['since']}})
        if parent is None:
            continue
        lease = secrets.token_hex(16)
        recovering = await queue.find_one_and_update({
            '_id': parent['_id'], 'state': {'$in': ['waiting', 'claimed', 'error']},
            'next': {'$lte': now_iso()}},
            {'$set': {'state': 'claimed', 'lease': lease, 'next': later(1200)}, '$inc': {'recovery_attempts': 1}},
            return_document=ReturnDocument.AFTER)
        if recovering:
            try:
                await telegram_digest.resume(db, parent, owner['actor'])
            except Exception:
                # One malformed manifest must not block claims for unrelated news.
                state = 'paused' if recovering['recovery_attempts'] >= 4 else 'error'
                await queue.update_one({'_id': parent['_id'], 'state': 'claimed', 'lease': lease}, {
                    '$set': {'state': state, 'next': later(600), 'finished_at': now_iso()}, '$unset': {'lease': ''}})
                continue
            await queue.update_one({'_id': parent['_id'], 'state': 'claimed', 'lease': lease}, {
                '$set': {'state': 'ready', 'finished_at': now_iso(), 'next': later(600)}, '$unset': {'lease': ''}})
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
    if request.get("action") == "capabilities":
        return {"status": "ok", "digest": 1}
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
    action = request.get("action")
    item = await db.editorial_imports.find_one({**candidates(owner["since"]), "_id": key})
    if action in {'digest', 'error'}:
        from services import telegram_digest
        parent = await db.editorial_imports.find_one({
            '_id': key, 'telegram_digest_parent': True, 'status': 'digest',
            'created_at': {'$gte': owner['since']}, 'kind': 'news', 'source_id': 'zhaba', 'target_id': None})
        if parent is not None:
            count = await telegram_digest.resume(db, parent, owner['actor'])
        elif item is not None and action == 'digest':
            count = await telegram_digest.save(db, item, request['items'], owner['actor'])
        else:
            count = None
        if count is not None:
            await db.telegram_news_jobs.update_one(claim, {
                '$set': {'state': 'ready', 'next': later(600), 'finished_at': now_iso()}, '$unset': {'lease': ''}})
            return {'status': 'ready', 'count': count}
    if action == "digest" or not item or item["revision"] != 1 or item.get("telegram_draft"):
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
    fields = {"state": outcome, "next": later(600), "finished_at": now_iso()}
    category = request.get('category')
    if action == 'skip' and item and item.get('source_id') == 'zhaba' and isinstance(category, str) and category in SKIP_CATEGORIES:
        fields['category'] = category
    await db.telegram_news_jobs.update_one(claim, {
        "$set": fields, "$unset": {"lease": ""}})
    return {"status": outcome}


async def main():
    try:
        db = await get_db()
        if db.name != "humorpedia":
            raise ValueError("Wrong deployment")
        raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
        if len(raw) > MAX_REQUEST:
            raise ValueError('Запрос превышает 512 KiB')
        result = await work(db, json.loads(raw))
        print("NEWS_JOB:" + json.dumps(result, ensure_ascii=False))
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(main())
