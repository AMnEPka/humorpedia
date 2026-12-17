from typing import Literal

from fastapi import APIRouter, Depends, Query, Response

from models.homepage import HomepageSettings
from services.homepage import editor_homepage, load_homepage_settings, public_homepage, save_homepage_settings, search_home_items
from utils.auth import require_editor
from utils.database import get_db


router = APIRouter(prefix="/homepage", tags=["homepage"])


@router.get("")
async def read_homepage():
    return await public_homepage(await get_db())


@router.get("/data")
async def read_home_data(response: Response, exclude: str = Query(default="", max_length=2000), prefer: str = Query(default="", max_length=2000)):
    from services.polls import home_poll
    from services.public_home import load_home_data
    from services.public_reads import invoke_public_read

    db = await get_db()
    response.headers["Cache-Control"] = "no-store"
    excluded = dict(value.split(":", 1) for value in exclude.split(",") if ":" in value)
    preferred = dict(value.split(":", 1) for value in prefer.split(",") if ":" in value)
    return await load_home_data(db, await public_homepage(db), read_feed=invoke_public_read,
                                read_poll=home_poll, exclude_random=excluded, prefer_random=preferred)


@router.get("/settings", dependencies=[Depends(require_editor)])
async def read_settings():
    db = await get_db()
    return await editor_homepage(db, await load_homepage_settings(db))


@router.put("/settings", dependencies=[Depends(require_editor)])
async def update_settings(settings: HomepageSettings):
    return await save_homepage_settings(await get_db(), settings)


@router.get("/options", dependencies=[Depends(require_editor)])
async def get_options(kind: Literal["news", "articles", "team", "person", "show", "poll", "quiz"], q: str = Query(min_length=2, max_length=80)):
    if len(q.strip()) < 2:
        return []
    return await search_home_items(await get_db(), kind, q)
