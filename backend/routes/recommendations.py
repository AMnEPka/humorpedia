"""Public recommendations and administrator-managed global settings."""
from fastapi import APIRouter, Depends, Query, Response

from models.recommendation import RecommendationResultType, RecommendationSettings
from services.recommendations import (
    recommendation_settings_view,
    recommendations_for,
    save_recommendation_settings,
    search_recommendation_pages,
)
from utils.auth import require_admin
from utils.database import get_db

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


def _card_labels(items):
    """Public category names are independent of the recommendation index."""
    return [{**item, "type_label": "Персона"} if item.get("type") == "person" else item for item in items]


@router.get("/settings", dependencies=[Depends(require_admin)])
async def get_settings(response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    return await recommendation_settings_view(await get_db())


@router.put("/settings", dependencies=[Depends(require_admin)])
async def update_settings(settings: RecommendationSettings, response: Response):
    response.headers["Cache-Control"] = "private, no-store"
    db = await get_db()
    await save_recommendation_settings(db, settings)
    return await recommendation_settings_view(db)


@router.get("/pages", dependencies=[Depends(require_admin)])
async def search_pages(
    response: Response,
    content_type: RecommendationResultType,
    search: str = Query(min_length=2, max_length=200),
):
    response.headers["Cache-Control"] = "private, no-store"
    items = await search_recommendation_pages(await get_db(), content_type, search)
    return {"items": _card_labels(items)}


@router.get("")
@router.get("/")
async def get_recommendations(
    content_type: str,
    content_id: str,
    limit: int | None = Query(None, ge=1, le=12),
):
    result = await recommendations_for(await get_db(), content_type, content_id, limit)
    return {**result, "items": _card_labels(result["items"])}
