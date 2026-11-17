"""Poll CRUD, public state and voting."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from models.poll import Poll, PollCreate, PollUpdate, PollVoteCreate
from services.polls import home_poll, poll_for_public, record_vote, retract_vote, supports_home_poll
from utils.auth import get_current_user, require_editor
from utils.database import get_db
from utils.poll_visitor import POLL_HEADER, browser_poll_voter, set_poll_cache_headers
from utils.rate_limit import limiter

router = APIRouter(prefix="/polls", tags=["polls"])


@router.get("", dependencies=[Depends(require_editor)])
@router.get("/", dependencies=[Depends(require_editor)])
async def list_polls(
    response: Response,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    status: str | None = None,
):
    response.headers["Cache-Control"] = "private, no-store"
    db = await get_db()
    query = {"status": status} if status else {}
    items = await db.polls.find(query).sort("updated_at", -1).skip(skip).limit(limit).to_list(limit)
    return {"items": items, "total": await db.polls.count_documents(query)}


@router.post("", dependencies=[Depends(require_editor)])
@router.post("/", dependencies=[Depends(require_editor)])
async def create_poll(data: PollCreate):
    _validate_home_settings(data.model_dump())
    db = await get_db()
    poll = Poll(**data.model_dump()).model_dump(by_alias=True)
    if poll.get("old_id") is None:
        poll.pop("old_id", None)
    poll["created_at"] = poll["created_at"].isoformat()
    poll["updated_at"] = poll["updated_at"].isoformat()
    await db.polls.insert_one(poll)
    return {"id": poll["_id"]}


@router.get("/home")
async def get_home_poll(request: Request, response: Response):
    set_poll_cache_headers(response)
    voter = browser_poll_voter(request, response, surface="home")
    return await home_poll(await get_db(), voter)


@router.get("/home/session", status_code=204)
async def initialize_poll_session(request: Request, response: Response):
    set_poll_cache_headers(response)
    browser_poll_voter(request, response, surface="home")


@router.post("/home/{poll_id}/vote")
@limiter.limit("10/minute")
async def vote_on_home(poll_id: str, data: PollVoteCreate, request: Request, response: Response):
    set_poll_cache_headers(response)
    voter = browser_poll_voter(request, response, surface="home")
    return await record_vote(await get_db(), poll_id, voter, data.option_id, home=True)


@router.delete("/home/{poll_id}/vote")
@limiter.limit("10/minute")
async def cancel_vote_on_home(poll_id: str, request: Request, response: Response):
    set_poll_cache_headers(response)
    voter = browser_poll_voter(request, response, surface="home")
    return await retract_vote(await get_db(), poll_id, voter, home=True)


@router.get("/{poll_id}")
async def get_poll(
    poll_id: str, request: Request, response: Response, user: dict | None = Depends(get_current_user),
):
    set_poll_cache_headers(response, authorization=True)
    if request.headers.get(POLL_HEADER) == "standalone":
        voter = browser_poll_voter(request, response, surface="standalone")
    else:
        voter = str(user["_id"]) if user else None
    return await poll_for_public(await get_db(), poll_id, voter)


@router.get("/{poll_id}/edit", dependencies=[Depends(require_editor)])
async def get_poll_for_edit(poll_id: str, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    poll = await (await get_db()).polls.find_one({"_id": poll_id})
    if not poll:
        raise HTTPException(status_code=404, detail="Опрос не найден")
    return poll


@router.put("/{poll_id}", dependencies=[Depends(require_editor)])
async def update_poll(poll_id: str, data: PollUpdate):
    db = await get_db()
    current = await db.polls.find_one({"_id": poll_id})
    if not current:
        raise HTTPException(status_code=404, detail="Опрос не найден")
    changes = data.model_dump(exclude_unset=True)
    _validate_home_settings({**current, **changes})
    if "options" in changes:
        used = await db.poll_votes.distinct("option_id", {"poll_id": poll_id})
        historical = {
            str(option.get("id")) for option in current.get("options") or []
            if int(option.get("historical_votes") or 0) > 0
        }
        removed = (set(map(str, used)) | historical) - {str(option["id"]) for option in changes["options"]}
        if removed:
            raise HTTPException(status_code=409, detail="Нельзя удалить вариант, за который уже голосовали")
    changes["updated_at"] = datetime.now(timezone.utc).isoformat()
    await db.polls.update_one({"_id": poll_id}, {"$set": changes})
    return {"id": poll_id, "updated": True}


@router.delete("/{poll_id}", dependencies=[Depends(require_editor)])
async def archive_poll(poll_id: str):
    result = await (await get_db()).polls.update_one(
        {"_id": poll_id},
        {"$set": {"status": "archived", "updated_at": datetime.now(timezone.utc).isoformat()}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Опрос не найден")
    return {"id": poll_id, "archived": True}


async def _standalone_vote_identity(
    request: Request, response: Response, user: dict | None = Depends(get_current_user),
) -> str:
    set_poll_cache_headers(response, authorization=True)
    if request.headers.get(POLL_HEADER) == "standalone":
        return browser_poll_voter(request, response, surface="standalone")
    if not user:
        raise HTTPException(status_code=401, detail="Необходима авторизация")
    if "vote" not in (user.get("permissions") or []):
        raise HTTPException(status_code=403, detail="Голосование недоступно для этого аккаунта")
    return str(user["_id"])


def _validate_home_settings(poll: dict) -> None:
    if not poll.get("show_on_home"):
        return
    if poll.get("archive_mode") or not supports_home_poll(poll):
        raise HTTPException(status_code=422, detail="На главной можно разместить опрос с 2–5 вариантами без архивного статуса")
    if poll.get("voting_closed"):
        raise HTTPException(status_code=422, detail="На главной можно разместить только открытый опрос")
    if poll.get("show_results_before_vote"):
        raise HTTPException(status_code=422, detail="В опросе на главной результаты доступны после голосования")


@router.post("/{poll_id}/vote")
@limiter.limit("10/minute")
async def vote(
    poll_id: str, data: PollVoteCreate, request: Request, response: Response,
    voter: str = Depends(_standalone_vote_identity),
):
    return await record_vote(await get_db(), poll_id, voter, data.option_id)


@router.delete("/{poll_id}/vote")
@limiter.limit("10/minute")
async def cancel_vote(
    poll_id: str, request: Request, response: Response, voter: str = Depends(_standalone_vote_identity),
):
    return await retract_vote(await get_db(), poll_id, voter)
