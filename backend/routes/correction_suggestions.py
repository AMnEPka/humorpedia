"""Public correction suggestions and their editorial queue."""

from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute

from models.correction_suggestion import (
    CLOSED_SUGGESTION_STATUSES,
    OPEN_SUGGESTION_STATUSES,
    CorrectionSuggestionCreate,
    CorrectionSuggestionReview,
    CorrectionSuggestionStatus,
    build_suggestion,
)
from utils.auth import require_editor
from utils.database import get_db
from utils.rate_limit import limiter


RETENTION_REVIEW_AFTER = timedelta(days=90)
# Give the asynchronous MongoDB TTL monitor a day before the 14-day limit.
CLOSED_SUGGESTION_LIFETIME = timedelta(days=13)


class CorrectionSuggestionRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        if "POST" not in self.methods:
            return handler

        async def handle(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                # Missing fields can cause default validation to echo the full appeal.
                raise HTTPException(
                    status_code=422,
                    detail="Проверьте заполнение формы и согласие. Если текст согласия обновился, перезагрузите страницу.",
                ) from exc

        return handle


router = APIRouter(
    prefix="/correction-suggestions",
    tags=["correction-suggestions"],
    route_class=CorrectionSuggestionRoute,
)


def _retention_due_query(cutoff: str) -> dict:
    return {
        "status": {"$in": OPEN_SUGGESTION_STATUSES},
        "created_at": {"$lte": cutoff},
        "retention_checked_at": None,
    }


@router.post("", response_model=dict, status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("5/hour")
async def create_correction_suggestion(data: CorrectionSuggestionCreate, request: Request):
    """Accept a plain-text suggestion without changing public content."""
    if data.website:
        # Bots commonly fill every input. Return the normal response without storing spam.
        return {"accepted": True}

    document = build_suggestion(data)
    await (await get_db()).correction_suggestions.insert_one(document)
    return {"accepted": True, "id": document["_id"]}


@router.get("", response_model=dict, dependencies=[Depends(require_editor)])
async def list_correction_suggestions(
    response: Response,
    status_filter: Optional[Literal["new", "in_review", "fixed", "rejected"]] = Query(
        default=None, alias="status"
    ),
    retention_due: bool = False,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
):
    response.headers["Cache-Control"] = "private, no-store"
    db = await get_db()
    cutoff = (datetime.now(timezone.utc) - RETENTION_REVIEW_AFTER).isoformat()
    query = _retention_due_query(cutoff) if retention_due else {}
    if status_filter:
        if retention_due and status_filter not in OPEN_SUGGESTION_STATUSES:
            return {"items": [], "total": 0, "skip": skip, "limit": limit}
        query["status"] = status_filter
    total = await db.correction_suggestions.count_documents(query)
    items = await (
        db.correction_suggestions.find(query)
        .sort("created_at", 1 if retention_due else -1)
        .skip(skip)
        .limit(limit)
        .to_list(limit)
    )
    for item in items:
        created_at = item.get("created_at")
        item["retention_due"] = (
            item.get("status") in OPEN_SUGGESTION_STATUSES
            and isinstance(created_at, str)
            and created_at <= cutoff
            and item.get("retention_checked_at") is None
        )
    return {"items": items, "total": total, "skip": skip, "limit": limit}


@router.patch("/{suggestion_id}", response_model=dict)
async def review_correction_suggestion(
    suggestion_id: str,
    data: CorrectionSuggestionReview,
    user: dict = Depends(require_editor),
):
    if data.status == CorrectionSuggestionStatus.NEW:
        raise HTTPException(status_code=422, detail="Вернуть предложение в статус «Новое» нельзя")

    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    changes = {
        "status": data.status.value,
        "admin_comment": data.admin_comment or None,
        "reviewed_by": user["_id"],
        "reviewed_at": now_iso,
        "updated_at": now_iso,
    }
    if data.status.value in CLOSED_SUGGESTION_STATUSES:
        changes["expires_at"] = now + CLOSED_SUGGESTION_LIFETIME
    collection = (await get_db()).correction_suggestions
    result = await collection.update_one(
        {"_id": suggestion_id, "status": {"$in": OPEN_SUGGESTION_STATUSES}},
        {"$set": changes},
    )
    if result.matched_count == 0:
        existing = await collection.find_one({"_id": suggestion_id}, {"status": 1})
        if not existing:
            raise HTTPException(status_code=404, detail="Предложение не найдено")
        raise HTTPException(status_code=409, detail="Предложение уже обработано")
    return {"id": suggestion_id, "status": data.status.value}


@router.patch("/{suggestion_id}/retention-check", response_model=dict)
async def mark_retention_checked(suggestion_id: str, user: dict = Depends(require_editor)):
    now = datetime.now(timezone.utc)
    cutoff = (now - RETENTION_REVIEW_AFTER).isoformat()
    now_iso = now.isoformat()
    collection = (await get_db()).correction_suggestions
    result = await collection.update_one(
        {"_id": suggestion_id, **_retention_due_query(cutoff)},
        {"$set": {"retention_checked_at": now_iso, "retention_checked_by": user["_id"], "updated_at": now_iso}},
    )
    if result.matched_count == 0:
        if not await collection.find_one({"_id": suggestion_id}, {"_id": 1}):
            raise HTTPException(status_code=404, detail="Предложение не найдено")
        raise HTTPException(status_code=409, detail="Проверка хранения для этого обращения недоступна")
    return {"id": suggestion_id, "retention_checked_at": now_iso}
