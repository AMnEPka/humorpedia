"""Shared invariant between opt-in module pages and canonical seasons."""
from fastapi import HTTPException


class KVNFormatConflict(HTTPException):
    pass


def is_modules_page(page: dict) -> bool:
    return page.get("page_format") == "modules"


def require_canonical_page(page: dict, patch: dict | None = None) -> None:
    if is_modules_page(page) or (patch or {}).get("page_format") == "modules":
        raise KVNFormatConflict(409, "Модульная страница не может быть каноническим сезоном.")


async def validate_modules_page(db, page: dict) -> None:
    if not is_modules_page(page):
        return
    if page.get("season_data"):
        raise HTTPException(409, "Формат modules конфликтует с данными сезона.")
    page_id = str(page.get("_id") or page.get("id"))
    if await db.seasons.find_one({"page_collection": "kvn", "page_id": page_id}):
        raise HTTPException(409, "Формат modules конфликтует с каноническим сезоном.")
