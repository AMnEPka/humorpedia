import re

from fastapi import HTTPException

from models.homepage import HomepageSettings
from services.show_teams import KVN_ONLY
from services.service_pages import ARTICLE_FEED_QUERY, is_removed_path


SETTINGS_ID = "homepage"
COLLECTIONS = {
    "news": "news", "articles": "articles", "team": "teams", "person": "people",
    "show": "shows", "poll": "polls", "quiz": "quizzes",
}
CARD_FIELDS = {
    "_id": 1, "slug": 1, "full_path": 1, "title": 1, "name": 1, "full_name": 1,
    "cover_image": 1, "image": 1, "poster": 1, "photo": 1, "logo": 1,
    "city": 1, "location": 1, "facts": 1, "excerpt": 1, "important": 1, "published_at": 1, "questions_count": 1,
}
HOME_POLL_QUERY = {
    "status": "published", "archive_mode": {"$ne": True}, "voting_closed": {"$ne": True},
    "show_on_home": True, "options.1": {"$exists": True}, "options.5": {"$exists": False},
}


async def load_homepage_settings(db) -> HomepageSettings:
    stored = await db.site_settings.find_one({"_id": SETTINGS_ID})
    return HomepageSettings.model_validate(stored or {})


def available_home_item(kind):
    if kind == "articles":
        return {"status": "published", **ARTICLE_FEED_QUERY}
    if kind == "poll":
        return dict(HOME_POLL_QUERY)
    if kind == "team":
        return {"status": "published", **KVN_ONLY}
    return {"status": "published"}


async def _resolve(db, kind, ids):
    if not ids:
        return []
    projection = {"question": 1} if kind == "poll" else CARD_FIELDS
    docs = await db[COLLECTIONS[kind]].find({**available_home_item(kind), "_id": {"$in": ids}}, projection).to_list(len(ids))
    by_id = {doc["_id"]: doc for doc in docs}
    return [by_id[item_id] for item_id in ids if item_id in by_id]


async def manual_feed(db, kind, feed):
    return await _resolve(db, kind, feed.ids)


async def public_homepage(db):
    stored = await db.site_settings.find_one({"_id": SETTINGS_ID})
    settings = HomepageSettings.model_validate(stored or {})
    result = settings.model_dump(exclude={"news": {"ids"}, "articles": {"ids"}, "cards": {"__all__": {"selected_id"}}})
    result["links"] = [link for link in result["links"] if not is_removed_path(link["path"])]
    for kind in ("news", "articles"):
        feed = getattr(settings, kind)
        if feed.enabled and feed.mode == "manual":
            result[kind]["items"] = await manual_feed(db, kind, feed)
    for card, payload in zip(settings.cards, result["cards"]):
        if card.enabled and card.mode == "manual" and card.selected_id and card.kind != "poll":
            items = await _resolve(db, card.kind, [card.selected_id])
            payload["item"] = items[0] if items else None
    if not stored or "cards" not in stored:
        # Чистые дефолты следуют макету; явный редакторский порядок остаётся исходным.
        person = next((card for card in result["cards"] if card["kind"] == "person"), None)
        if person:
            result["cards"].remove(person)
            result["cards"].insert(0, person)
    return result


def _option(item):
    return {"id": item["_id"], "title": item.get("question") or item.get("title") or item.get("name") or item.get("full_name") or item["_id"],
            "path": item.get("full_path") or item.get("slug") or ""}


async def editor_homepage(db, settings):
    selected = []
    for kind in ("news", "articles"):
        selected.extend(await manual_feed(db, kind, getattr(settings, kind)))
    for card in settings.cards:
        if card.selected_id:
            selected.extend(await _resolve(db, card.kind, [card.selected_id]))
    return {"settings": settings.model_dump(), "selected": [_option(item) for item in selected]}


async def save_homepage_settings(db, settings):
    for kind in ("news", "articles"):
        feed = getattr(settings, kind)
        if feed.enabled and feed.mode == "manual" and len(await manual_feed(db, kind, feed)) != len(feed.ids):
            raise HTTPException(422, f"Проверьте публикацию выбранных материалов в блоке «{feed.title}»")
    for card in settings.cards:
        if settings.random_enabled and card.enabled and card.mode == "manual" and not await _resolve(db, card.kind, [card.selected_id] if card.selected_id else []):
            raise HTTPException(422, "Выберите опубликованный материал для каждой включённой ручной карточки")
    payload = settings.model_dump()
    await db.site_settings.update_one({"_id": SETTINGS_ID}, {"$set": payload}, upsert=True)
    return payload


async def search_home_items(db, kind, query):
    text_filter = {"$regex": re.escape(query.strip()), "$options": "i"}
    query_fields = ["question"] if kind == "poll" else ["title", "name", "full_name", "slug"]
    query = {"$and": [available_home_item(kind), {"$or": [{field: text_filter} for field in query_fields]}]}
    projection = {"question": 1, "title": 1, "name": 1, "full_name": 1, "slug": 1, "full_path": 1}
    items = await db[COLLECTIONS[kind]].find(query, projection).sort([("title", 1), ("_id", 1)]).limit(20).to_list(20)
    return [_option(item) for item in items]
