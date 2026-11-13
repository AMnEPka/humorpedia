"""Poll result aggregation and atomic one-user-one-vote writes."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError


HOME_OPTION_LIMIT = 5


def supports_home_poll(poll: dict) -> bool:
    return 2 <= len(poll.get("options") or []) <= HOME_OPTION_LIMIT


def serialize_poll(poll: dict, live_counts: dict[str, int], *, selected_option_id: str | None = None,
                   reveal_results: bool = False) -> dict:
    archive_mode = bool(poll.get("archive_mode"))
    if archive_mode:
        live_counts = {}
        selected_option_id = None
        reveal_results = True
    options = []
    total = 0
    for option in poll.get("options") or []:
        votes = int(option.get("historical_votes") or 0) + int(live_counts.get(str(option.get("id")), 0))
        total += votes
        options.append({"id": str(option.get("id")), "text": option.get("text") or "", "votes": votes})
    for option in options:
        option["percent"] = round(option["votes"] * 100 / total, 1) if total else 0.0
        if not reveal_results:
            option.pop("votes", None)
            option.pop("percent", None)
    return {
        "id": str(poll.get("_id")),
        "question": poll.get("question") or "",
        "status": poll.get("status") or "draft",
        "archive_mode": archive_mode,
        "can_vote": not archive_mode and selected_option_id is None,
        "options": options,
        "selected_option_id": selected_option_id,
        "results_visible": reveal_results,
        "total_votes": total if reveal_results else None,
    }


async def live_vote_counts(db, poll_id: str) -> dict[str, int]:
    rows = await (await db.poll_votes.aggregate([
        {"$match": {"poll_id": poll_id}},
        {"$group": {"_id": "$option_id", "count": {"$sum": 1}}},
    ])).to_list(None)
    return {str(row["_id"]): int(row["count"]) for row in rows}


async def poll_for_public(db, poll_id: str, user: dict | None = None) -> dict:
    poll = await db.polls.find_one({"_id": poll_id})
    if not poll or poll.get("status") != "published":
        raise HTTPException(status_code=404, detail="Опрос не найден")
    if poll.get("archive_mode"):
        return serialize_poll(poll, {}, reveal_results=True)
    selected = None
    if user:
        vote = await db.poll_votes.find_one({"poll_id": poll_id, "user_id": str(user["_id"])})
        selected = str(vote["option_id"]) if vote else None
    reveal = selected is not None or (not poll.get("show_on_home") and bool(poll.get("show_results_before_vote")))
    counts = await live_vote_counts(db, poll_id) if reveal else {}
    return serialize_poll(poll, counts, selected_option_id=selected, reveal_results=reveal)


async def home_poll(db, voter_id: str | None) -> dict | None:
    poll = await db.polls.find_one({
        "status": "published", "archive_mode": {"$ne": True}, "show_on_home": True,
        "options.1": {"$exists": True}, "options.5": {"$exists": False},
    }, sort=[("created_at", -1), ("_id", -1)])
    if not poll:
        return None
    poll_id = str(poll["_id"])
    vote = await db.poll_votes.find_one({"poll_id": poll_id, "user_id": voter_id}) if voter_id else None
    selected = str(vote["option_id"]) if vote else None
    counts = await live_vote_counts(db, poll_id) if selected is not None else {}
    return serialize_poll(poll, counts, selected_option_id=selected, reveal_results=selected is not None)


async def _votable_poll(db, poll_id: str, *, home: bool = False) -> dict:
    poll = await db.polls.find_one({"_id": poll_id})
    if not poll or poll.get("status") != "published":
        raise HTTPException(status_code=404, detail="Опрос не найден")
    if poll.get("archive_mode"):
        raise HTTPException(status_code=409, detail="Опрос находится в архиве. Голосование завершено.")
    if home and (not poll.get("show_on_home") or not supports_home_poll(poll)):
        raise HTTPException(status_code=404, detail="Опрос недоступен на главной")
    return poll


async def record_vote(db, poll_id: str, user_id: str, option_id: str, *, home: bool = False) -> dict:
    poll = await _votable_poll(db, poll_id, home=home)
    if option_id not in {str(option.get("id")) for option in poll.get("options") or []}:
        raise HTTPException(status_code=422, detail="Вариант ответа не найден")
    now = datetime.now(timezone.utc).isoformat()
    try:
        await db.poll_votes.insert_one({
            "_id": f"{poll_id}:{user_id}",
            "poll_id": poll_id,
            "user_id": str(user_id),
            "option_id": option_id,
            "created_at": now,
        })
    except DuplicateKeyError:
        raise HTTPException(status_code=409, detail="Вы уже голосовали в этом опросе") from None
    counts = await live_vote_counts(db, poll_id)
    return serialize_poll(poll, counts, selected_option_id=option_id, reveal_results=True)


async def retract_vote(db, poll_id: str, user_id: str, *, home: bool = False) -> dict:
    poll = await _votable_poll(db, poll_id, home=home)
    await db.poll_votes.delete_one({"poll_id": poll_id, "user_id": user_id})
    return serialize_poll(poll, {}, reveal_results=False)
