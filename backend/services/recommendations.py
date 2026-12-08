"""Global, deterministic recommendations for the public "Читайте также" block."""
from __future__ import annotations

import html
import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

from bson import ObjectId
from fastapi import HTTPException

from models.recommendation import RecommendationSettings
from services.service_pages import ARTICLE_FEED_QUERY, is_support_article, is_removed_path
from services.show_teams import team_url
from utils.search import literal_search_pattern


SETTINGS_ID = "recommendations"
CANDIDATE_POOL_PER_TYPE = 60
RELEVANT_POOL_PER_TYPE = 200
RECOMMENDATION_ORDER = [("featured", -1), ("views", -1), ("published_at", -1), ("_id", 1)]


async def create_recommendation_indexes(ensure_index, db) -> None:
    # Full sort indexes avoid changing the leading fields of unsorted relevance queries.
    for collection in ("people", "teams", "shows", "kvn"):
        await ensure_index(db[collection], RECOMMENDATION_ORDER, name="recommendation_order_1")

INTERNAL_HOSTS = {"humorpedia.ru", "www.humorpedia.ru", "dev.humorpedia.ru", "localhost", "127.0.0.1"}
HREF_RE = re.compile(r"href\s*=\s*['\"]([^'\"]+)['\"]", re.IGNORECASE)
MOSCOW_TZ = timezone(timedelta(hours=3))
SERVICE_SHOW_TITLE = {"$regex": r"^\s*(?:Раунды|Тексты|Команды)\s*$", "$options": "i"}

SOURCE_COLLECTIONS = {
    "article": "articles", "news": "news", "person": "people", "team": "teams",
    "show": "shows", "city": "cities", "kvn": "kvn",
}

RESULT_COLLECTIONS = {
    "article": "articles", "person": "people", "kvn_team": "teams", "show_team": "teams",
    "show": "shows", "city": "cities", "kvn": "kvn", "quiz": "quizzes", "news": "news",
}

RESULT_LABELS = {
    "article": "Статья", "person": "Человек", "kvn_team": "Команда КВН",
    "show_team": "Команда шоу", "show": "Шоу", "city": "Город", "kvn": "КВН",
    "quiz": "Квиз", "news": "Новость",
}

TARGET_KEYS = {
    "article": "articles", "news": "news", "person": "people", "show": "shows",
    "city": "cities", "kvn": "kvn",
}

RELATION_FIELDS: dict[str, dict[str, tuple[str, ...]]] = {
    "article": {
        "article": ("related_article_ids",), "person": ("related_person_ids",),
        "team": ("related_team_ids",), "show": ("related_show_ids",),
    },
    "news": {
        "article": ("related_article_ids",), "person": ("related_person_ids",),
        "team": ("related_team_ids",), "show": ("related_show_ids",),
    },
    "person": {"article": ("article_ids",), "team": ("team_ids",), "show": ("show_ids",)},
    "team": {
        "article": ("article_ids",), "person": ("member_ids",),
        "team": ("related_team_ids",), "show": ("show_ids", "show_id"),
    },
    "show": {
        "article": ("article_ids",), "person": ("participant_ids", "related_person_ids"),
        "team": ("team_ids",), "show": ("related_show_ids",),
    },
    "city": {"person": ("related_person_ids",), "team": ("related_team_ids",)},
    "kvn": {
        "article": ("article_ids",), "person": ("person_ids",), "team": ("team_ids",),
        "kvn": ("related_kvn_ids", "parent_id", "child_kvn_ids"),
    },
    "quiz": {},
}

PROJECTION = {
    "important": 1, "title": 1, "name": 1, "full_name": 1, "slug": 1, "full_path": 1, "show_id": 1,
    "excerpt": 1, "description": 1, "cover_image": 1, "photo": 1, "logo": 1, "image": 1,
    "poster": 1, "header_image": 1, "published_at": 1, "created_at": 1, "tags": 1,
    "featured": 1, "rating": 1, "views": 1, "status": 1, "related_article_ids": 1,
    "related_person_ids": 1, "related_team_ids": 1, "related_show_ids": 1, "article_ids": 1,
    "team_ids": 1, "show_ids": 1, "member_ids": 1, "participant_ids": 1, "person_ids": 1,
    "related_kvn_ids": 1, "parent_id": 1, "child_kvn_ids": 1,
}


async def get_recommendation_settings(db) -> RecommendationSettings:
    stored = await db.site_settings.find_one({"_id": SETTINGS_ID})
    return RecommendationSettings.model_validate(stored or {})


def _mongo_ids(values) -> list[Any]:
    result: list[Any] = []
    for value in dict.fromkeys(str(item) for item in values):
        result.append(value)
        if ObjectId.is_valid(value):
            result.append(ObjectId(value))
    return result


async def _canonical_kvn_season_ids(db) -> set[str]:
    seasons = await db.seasons.find(
        {"page_collection": "kvn"}, {"page_id": 1},
    ).to_list(None)
    return {str(item["page_id"]) for item in seasons if item.get("page_id")}


def _show_child_query() -> dict[str, Any]:
    return {"$or": [
        {"parent_id": {"$exists": True, "$nin": [None, ""]}},
        {"full_path": {"$regex": r"/"}},
    ]}


async def _service_show_paths(db) -> list[str]:
    # Один пакетный поиск корней закрывает потомков с произвольными slug без N+1.
    documents = await db.shows.find({"$and": [
        _show_child_query(), {"$or": [{"title": SERVICE_SHOW_TITLE}, {"name": SERVICE_SHOW_TITLE}]},
    ]}, {"full_path": 1}).to_list(None)
    return list(dict.fromkeys(
        str(doc["full_path"]).strip("/") for doc in documents if doc.get("full_path")
    ))


async def save_recommendation_settings(db, settings: RecommendationSettings) -> dict[str, Any]:
    payload = settings.model_dump()
    # Старые клиенты не знают о списке: их PUT не должен отменять исключения.
    for field in ("excluded_items", "pinned_item"):
        if field not in settings.model_fields_set:
            payload.pop(field)
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    await db.site_settings.update_one({"_id": SETTINGS_ID}, {"$set": payload}, upsert=True)
    return (await get_recommendation_settings(db)).model_dump()


async def recommendation_settings_view(db) -> dict[str, Any]:
    settings = await get_recommendation_settings(db)
    payload = settings.model_dump()
    references = [*settings.excluded_items]
    if settings.pinned_item:
        references.append(settings.pinned_item)
    pages = {}
    for result_type in dict.fromkeys(item.type for item in references):
        ids = [item.id for item in references if item.type == result_type]
        documents = await db[RESULT_COLLECTIONS[result_type]].find(
            {"_id": {"$in": _mongo_ids(ids)}}, PROJECTION,
        ).to_list(None)
        pages.update({(result_type, doc["_id"]): doc for doc in documents})
    def describe(item):
        page = next((
            pages[(item.type, item_id)] for item_id in _mongo_ids([item.id])
            if (item.type, item_id) in pages
        ), {})
        return {
            **item.model_dump(),
            "title": page.get("title") or page.get("name") or page.get("full_name")
            or f"Страница не найдена ({item.id})",
            "url": _url(page, item.type),
        }
    payload["excluded_items"] = [describe(item) for item in settings.excluded_items]
    payload["pinned_item"] = describe(settings.pinned_item) if settings.pinned_item else None
    return payload


async def search_recommendation_pages(db, result_type: str, search: str) -> list[dict[str, Any]]:
    if len(search.strip()) < 2:
        return []
    pattern = {"$regex": literal_search_pattern(search.strip()), "$options": "i"}
    service_paths = await _service_show_paths(db) if result_type == "show" else []
    query = {
        **_candidate_query(result_type, service_paths),
        "$or": [{field: pattern} for field in ("title", "name", "full_name", "slug")],
    }
    if result_type == "kvn":
        ids = await _canonical_kvn_season_ids(db)
        if ids:
            query["_id"] = {"$nin": _mongo_ids(ids)}
    documents = await db[RESULT_COLLECTIONS[result_type]].find(query, PROJECTION).sort(
        [("title", 1), ("_id", 1)],
    ).to_list(20)
    return [item for doc in documents if (item := public_item(doc, result_type))]


def _number(value: Any) -> float:
    if isinstance(value, dict):
        value = value.get("average", 0)
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _timestamp(value: Any) -> float:
    if isinstance(value, datetime):
        return value.timestamp()
    if not value:
        return 0.0
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _base_type(value: str) -> str:
    return "team" if value in {"kvn_team", "show_team"} else value


def _relation_ids(document: dict[str, Any], source_type: str, target_type: str) -> set[str]:
    result: set[str] = set()
    for field in RELATION_FIELDS.get(source_type, {}).get(target_type, ()):
        value = document.get(field)
        values = value if isinstance(value, list) else [value]
        result.update(str(item) for item in values if item)
    return result


def _directly_related(source: dict[str, Any], source_type: str, candidate: dict[str, Any]) -> bool:
    source_id = str(source.get("_id") or source.get("id") or "")
    candidate_id = str(candidate.get("_id") or candidate.get("id") or "")
    candidate_type = _base_type(str(candidate.get("_recommendation_type") or ""))
    return (
        candidate_id in _relation_ids(source, source_type, candidate_type)
        or source_id in _relation_ids(candidate, candidate_type, source_type)
    )


def _common_tags(source: dict[str, Any], candidate: dict[str, Any]) -> set[str]:
    source_tags = {str(tag).strip().casefold() for tag in source.get("tags") or [] if str(tag).strip()}
    candidate_tags = {str(tag).strip().casefold() for tag in candidate.get("tags") or [] if str(tag).strip()}
    return source_tags & candidate_tags


def _is_related(source: dict[str, Any], source_type: str, candidate: dict[str, Any]) -> bool:
    return _directly_related(source, source_type, candidate) or bool(_common_tags(source, candidate))


def rank_candidates(
    source: dict[str, Any], source_type: str, candidates: list[dict[str, Any]], result_types: list[str],
) -> list[dict[str, Any]]:
    """Rank mixed content stably: explicit relations, tags, then popularity and recency."""
    type_order = {item_type: index for index, item_type in enumerate(result_types)}

    def key(item: dict[str, Any]):
        return (
            -int(_directly_related(source, source_type, item)), -len(_common_tags(source, item)),
            -int(bool(item.get("featured"))), -_number(item.get("rating")),
            -int(item.get("views") or 0), -_timestamp(item.get("published_at") or item.get("created_at")),
            type_order.get(str(item.get("_recommendation_type")), len(type_order)),
            str(item.get("_id") or item.get("id") or ""),
        )

    return sorted(candidates, key=key)


def _normalize_internal_url(value: str) -> str | None:
    value = html.unescape(value).strip()
    if not value or value.startswith(("#", "mailto:", "tel:", "javascript:")):
        return None
    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc:
        if parsed.scheme not in {"http", "https"} or (parsed.hostname or "").lower() not in INTERNAL_HOSTS:
            return None
    path = parsed.path.strip()
    if not path:
        return None
    if not path.startswith("/"):
        path = f"/{path}"
    path = re.sub(r"/{2,}", "/", path)
    return path.rstrip("/") or "/"


def source_internal_urls(source: dict[str, Any]) -> set[str]:
    """Collect public links already rendered from stored page data."""
    result: set[str] = set()

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            for nested in value.values():
                visit(nested)
            return
        if isinstance(value, (list, tuple, set)):
            for nested in value:
                visit(nested)
            return
        if not isinstance(value, str):
            return
        for href in HREF_RE.findall(value):
            normalized = _normalize_internal_url(href)
            if normalized:
                result.add(normalized)
        if "<" not in value and (value.startswith("/") or "://" in value):
            normalized = _normalize_internal_url(value)
            if normalized:
                result.add(normalized)

    visit(source)
    return result


async def _team_dynamic_urls(db, source: dict[str, Any]) -> set[str]:
    """Links rendered from team memberships, projects and tournament participation."""
    source_id = str(source.get("_id") or source.get("id") or "")
    if not source_id:
        return set()

    result: set[str] = set()
    memberships = await db.memberships.find(
        {"team_id": source_id}, {"person_id": 1, "person_slug": 1},
    ).to_list(None)
    person_ids = {str(row["person_id"]) for row in memberships if row.get("person_id")}
    person_slugs = {str(row["person_slug"]) for row in memberships if row.get("person_slug")}
    if person_ids:
        people = await db.people.find(
            {"_id": {"$in": list(person_ids)}, "status": {"$ne": "archived"}}, {"slug": 1},
        ).to_list(None)
        person_slugs.update(str(person["slug"]) for person in people if person.get("slug"))
    result.update(f"/people/{slug}" for slug in person_slugs)

    if person_ids and not source.get("show_id"):
        appearances = await db.show_appearances.find(
            {"person_id": {"$in": list(person_ids)}, "excluded": {"$ne": True}},
            {"show_id": 1, "team_id": 1},
        ).to_list(None)
        show_ids = {str(row["show_id"]) for row in appearances if row.get("show_id")}
        team_ids = {str(row["team_id"]) for row in appearances if row.get("team_id")}
        if show_ids:
            shows = await db.shows.find(
                {"_id": {"$in": list(show_ids)}, "status": {"$ne": "archived"}},
                {"slug": 1, "full_path": 1},
            ).to_list(None)
            result.update(_url(show, "show") for show in shows if _url(show, "show"))
        if team_ids:
            teams = await db.teams.find(
                {"_id": {"$in": list(team_ids)}, "status": {"$ne": "archived"}},
                {"slug": 1, "show_id": 1, "full_path": 1},
            ).to_list(None)
            result.update(team_url(team) for team in teams if team.get("slug"))

    participations = await db.participations.find(
        {"team_id": source_id, "kind": "season", "season_status": {"$ne": "draft"}},
        {"season_path": 1, "tournament_id": 1},
    ).to_list(None)
    tournament_ids = {str(row["tournament_id"]) for row in participations if row.get("tournament_id")}
    for row in participations:
        if row.get("season_path"):
            result.add(str(row["season_path"]))
    if tournament_ids:
        tournaments = await db.tournaments.find(
            {"_id": {"$in": list(tournament_ids)}}, {"page_path": 1},
        ).to_list(None)
        result.update(str(item["page_path"]) for item in tournaments if item.get("page_path"))

    return {normalized for value in result if (normalized := _normalize_internal_url(value))}


async def page_visible_urls(db, source: dict[str, Any], content_type: str) -> set[str]:
    result = source_internal_urls(source)
    if content_type == "team":
        result.update(await _team_dynamic_urls(db, source))
    return result


def daily_order(
    candidates: list[dict[str, Any]], source_type: str, source_id: str, rotation_day: str, bucket: str,
) -> list[dict[str, Any]]:
    """Return a stable pseudo-random order that changes with the Moscow day."""
    seed = f"{source_type}:{source_id}:{rotation_day}:{bucket}"

    def key(item: dict[str, Any]) -> str:
        identity = f"{item.get('_recommendation_type', '')}:{item.get('_id') or item.get('id') or ''}"
        return hashlib.sha256(f"{seed}:{identity}".encode("utf-8")).hexdigest()

    return sorted(candidates, key=key)


def rank_articles(source: dict[str, Any], candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Backward-compatible helper for existing callers and focused tests."""
    source_type = str(source.get("content_type") or "article")
    prepared = [{**item, "_recommendation_type": "article"} for item in candidates]
    return rank_candidates(source, source_type, prepared, ["article"])


def _media(document: dict[str, Any], result_type: str) -> dict[str, Any] | None:
    fields = {
        "person": ("photo", "cover_image", "image", "poster", "logo", "header_image"),
        "kvn_team": ("logo", "poster", "photo", "image", "cover_image", "header_image"),
        "show_team": ("logo", "poster", "photo", "image", "cover_image", "header_image"),
        "show": ("poster", "cover_image", "image", "photo", "logo", "header_image"),
        "city": ("poster", "cover_image", "image", "photo", "logo", "header_image"),
    }.get(result_type, ("cover_image", "photo", "logo", "poster", "image", "header_image"))
    for field in fields:
        value = document.get(field)
        urls = [value] if isinstance(value, str) else (
            [value.get("url"), value.get("thumbnail")] if isinstance(value, dict) else []
        )
        for url in urls:
            if not isinstance(url, str) or not url.strip():
                continue
            if re.search(r"/images/pattern(?:-|/)", url, re.IGNORECASE):
                continue
            return {**value, "url": url.strip()} if isinstance(value, dict) else {"url": url.strip()}
    return None


def _summary(document: dict[str, Any]) -> str | None:
    value = document.get("excerpt") or document.get("description")
    if not isinstance(value, str) or not value.strip():
        return None
    text = re.sub(r"<[^>]+>", " ", html.unescape(value))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:177] + "…" if len(text) > 180 else text


def _url(document: dict[str, Any], result_type: str) -> str:
    slug = str(document.get("slug") or "").strip("/")
    full_path = str(document.get("full_path") or "").strip("/")
    if result_type == "article":
        return f"/articles/{slug}" if slug else ""
    if result_type == "news":
        return f"/news/{slug}" if slug else ""
    if result_type == "person":
        return f"/people/{slug}" if slug else ""
    if result_type in {"kvn_team", "show_team"}:
        return team_url(document) if slug else ""
    if result_type == "show":
        return f"/shows/{full_path or slug}" if (full_path or slug) else ""
    if result_type == "city":
        return f"/city/{slug}" if slug else ""
    if result_type == "kvn":
        return f"/{full_path or ('kvn/' + slug if slug else '')}" if (full_path or slug) else ""
    if result_type == "quiz":
        return f"/quizzes/{slug}" if slug else ""
    return ""


def public_item(document: dict[str, Any], result_type: str, *, manual: bool = False) -> dict[str, Any] | None:
    if result_type == "article" and is_support_article(document):
        return None
    if is_removed_path(document.get("full_path")):
        return None
    url = _url(document, result_type)
    if not url:
        return None
    return {
        "id": str(document.get("_id") or document.get("id") or ""), "type": result_type,
        "type_label": RESULT_LABELS[result_type],
        "title": document.get("title") or document.get("name") or document.get("full_name") or "",
        "slug": document.get("slug") or "", "excerpt": _summary(document),
        "cover_image": _media(document, result_type), "published_at": document.get("published_at"),
        **({"important": True} if result_type == "news" and document.get("important") is True else {}),
        "manual": manual, "url": url,
    }


def _candidate_query(result_type: str, service_show_paths: list[str] | None = None) -> dict[str, Any]:
    query: dict[str, Any] = {"status": {"$ne": "archived"}}
    if result_type == "article":
        query.update(ARTICLE_FEED_QUERY)
    if result_type == "kvn_team":
        query["show_id"] = None
    elif result_type == "show_team":
        query["show_id"] = {"$ne": None}
    elif result_type == "kvn":
        child = {"$or": [
            {"parent_id": {"$exists": True, "$nin": [None, ""]}},
            {"full_path": {"$regex": r"^[^/]+/[^/]+/"}},
        ]}
        year = {"$regex": r"(?:19|20)\d{2}"}
        named_season = {"$regex": r"(?:^|[.(:]\s*)сезон\s+.*(?:19|20)\d{2}", "$options": "i"}
        season_heading = {"$regex": r"^\s*(?:Команды сезона|Результаты игр)\s*$", "$options": "i"}
        query["$nor"] = [
            {"season_data.year": {"$gt": 0}},
            {"season_data.year": {"$regex": r"^(?:19|20)\d{2}$"}},
            {"$and": [child, {"page_format": "modules"}, {"$or": [
                {"title": named_season}, {"name": named_season},
                {"$and": [
                    {"$or": [{"title": year}, {"name": year}]},
                    {"$or": [{"modules.title": season_heading}, {"modules.data.title": season_heading}]},
                ]},
            ]}]},
        ]
    elif result_type == "show":
        child = _show_child_query()
        ordinal = (
            r"(?:первый|второй|третий|четв[её]ртый|пятый|шестой|седьмой|восьмой|девятый|десятый|"
            r"[а-яё]+надцатый|двадцатый|тридцатый|сороковой|[а-яё]+десятый|девяностый|сотый)"
        )
        season_title = {
            "$regex": (
                rf"(?:^|[\s.,:«(])(?:(?:\d+\s*[-–]?\s*(?:й|ый|ой)?|{ordinal})\s*сезон|"
                rf"сезон\s*[-–№]?\s*(?:\d+|{ordinal}))(?:$|[\s.,:»)])"
            ),
            "$options": "i",
        }
        season_slug = {
            "$regex": r"(?:^|/)(?:[^/]*[-_])?(?:(?:season|sezon)[-_]?\d+|\d+[-_](?:y[-_])?(?:season|sezon))(?:$|/)",
            "$options": "i",
        }
        query["$nor"] = [
            {"$and": [child, {"$or": [
                {"title": season_title}, {"name": season_title},
                {"full_path": season_slug}, {"slug": season_slug},
            ]}]},
            {"full_path": {"$regex": r"/(?:rounds|raundy|раунды|texts?|text\d+|teksty|тексты|teams|komandy|команды)(?:/|$)", "$options": "i"}},
            {"$and": [child, {"$or": [{"title": SERVICE_SHOW_TITLE}, {"name": SERVICE_SHOW_TITLE}]}]},
            {"full_path": {"$regex": r"(?:^|/)improv-teams/league(?:/|$)", "$options": "i"}},
        ]
        if service_show_paths:
            prefixes = "|".join(re.escape(path) for path in service_show_paths)
            query["$nor"].append({"full_path": {"$regex": rf"^/?(?:{prefixes})(?:/|$)"}})
    return query


def _relevance_clauses(source: dict[str, Any], source_type: str, result_type: str) -> list[dict[str, Any]]:
    target_type = _base_type(result_type)
    source_id = str(source.get("_id") or source.get("id") or "")
    clauses: list[dict[str, Any]] = []
    direct_ids = _relation_ids(source, source_type, target_type)
    if direct_ids:
        clauses.append({"_id": {"$in": list(direct_ids)}})
    for field in RELATION_FIELDS.get(target_type, {}).get(source_type, ()):
        clauses.append({field: source_id})
    tags = [str(tag).strip() for tag in source.get("tags") or [] if str(tag).strip()]
    if tags:
        clauses.append({"tags": {"$in": tags}})
    return clauses


async def _candidate_documents(
    db, source: dict[str, Any], source_type: str, result_type: str, excluded_ids: set[str] | None = None,
    service_show_paths: list[str] | None = None,
) -> list[dict[str, Any]]:
    collection = db[RESULT_COLLECTIONS[result_type]]
    base_query = _candidate_query(result_type, service_show_paths)
    if excluded_ids:
        base_query["_id"] = {"$nin": _mongo_ids(excluded_ids)}
    documents: list[dict[str, Any]] = []
    clauses = _relevance_clauses(source, source_type, result_type)
    if clauses:
        relevant_query = {**base_query, "$or": clauses}
        documents.extend(await collection.find(relevant_query, PROJECTION).to_list(RELEVANT_POOL_PER_TYPE))

    fallback = collection.find(base_query, PROJECTION).sort(RECOMMENDATION_ORDER).limit(CANDIDATE_POOL_PER_TYPE)
    documents.extend(await fallback.to_list(CANDIDATE_POOL_PER_TYPE))
    unique: dict[str, dict[str, Any]] = {}
    for document in documents:
        item_id = str(document.get("_id") or document.get("id") or "")
        if item_id and item_id not in unique:
            unique[item_id] = document
    return list(unique.values())


async def _resolve_source(db, content_type: str, content_id: str) -> tuple[dict[str, Any] | None, str]:
    query = {"$or": [
        {"_id": {"$in": _mongo_ids([content_id])}}, {"id": content_id},
        {"slug": content_id}, {"full_path": content_id},
    ]}
    collection_name = SOURCE_COLLECTIONS[content_type]
    source = await db[collection_name].find_one(query)
    if content_type == "kvn" and not source:
        source = await db.sections.find_one(query)
        collection_name = "sections"
    return source, collection_name


def _target_key(content_type: str, source: dict[str, Any]) -> str:
    if content_type == "team":
        return "show_teams" if source.get("show_id") else "kvn_teams"
    return TARGET_KEYS[content_type]


async def recommendations_for(
    db, content_type: str, content_id: str, limit: int | None = None, *, rotation_day: str | None = None,
) -> dict[str, Any]:
    if content_type not in SOURCE_COLLECTIONS:
        raise HTTPException(status_code=422, detail="Неподдерживаемый тип страницы")
    source, source_collection = await _resolve_source(db, content_type, content_id)
    if not source or source.get("status") == "archived" or (content_type == "article" and is_support_article(source)) or is_removed_path(source.get("full_path")):
        raise HTTPException(status_code=404, detail="Страница не найдена")

    settings = await get_recommendation_settings(db)
    effective_limit = min(settings.max_items, limit) if limit else settings.max_items
    base = {"enabled": False, "items": [], "max_items": effective_limit}
    if not settings.enabled or not getattr(settings.apply_to, _target_key(content_type, source)):
        return base

    result_types = list(settings.result_types)
    source_id = str(source.get("_id") or source.get("id") or "")
    excluded: set[tuple[str, str]] = {(source_collection, source_id)}
    source_result_type = (
        "show_team" if content_type == "team" and source.get("show_id")
        else "kvn_team" if content_type == "team"
        else content_type
    )
    source_url = _url(source, source_result_type)
    visible_urls = await page_visible_urls(db, source, content_type)
    used_urls = {_normalize_internal_url(source_url)} if source_url else set()
    used_urls.discard(None)

    manual_items: list[dict[str, Any]] = []
    excluded_by_type = {
        result_type: {item.id for item in settings.excluded_items if item.type == result_type}
        for result_type in RESULT_COLLECTIONS
    }
    pin = settings.pinned_item
    service_show_paths = await _service_show_paths(db) if "show" in result_types or (pin and pin.type == "show") else []
    if "kvn" in result_types or (pin and pin.type == "kvn"):
        excluded_by_type["kvn"].update(await _canonical_kvn_season_ids(db))
    if pin and pin.id not in excluded_by_type[pin.type]:
        pin_key = (RESULT_COLLECTIONS[pin.type], pin.id)
        if pin_key not in excluded:
            document = await db[pin_key[0]].find_one({
                **_candidate_query(pin.type, service_show_paths), "_id": {
                    "$in": _mongo_ids([pin.id]), "$nin": _mongo_ids(excluded_by_type[pin.type]),
                },
            }, PROJECTION)
            serialized = public_item(document, pin.type, manual=True) if document else None
            pin_url = _normalize_internal_url(serialized["url"]) if serialized else None
            if serialized and pin_url not in used_urls:
                manual_items.append({**serialized, "pinned": True})
                excluded.add((pin_key[0], serialized["id"]))
                used_urls.add(pin_url)
    manual_ids = list(dict.fromkeys(
        str(item) for item in source.get("related_article_ids") or []
        if item and str(item) not in excluded_by_type.get("article", set())
    ))
    if "article" in result_types and manual_ids and len(manual_items) < effective_limit:
        documents = await db.articles.find(
            {"_id": {
                "$in": _mongo_ids(manual_ids), "$nin": _mongo_ids(excluded_by_type["article"]),
            }, "status": {"$ne": "archived"}}, PROJECTION,
        ).to_list(None)
        by_id = {item["_id"]: item for item in documents}
        for item_id in manual_ids:
            document = next((by_id[key] for key in _mongo_ids([item_id]) if key in by_id), None)
            if not document:
                continue
            key = ("articles", str(document["_id"]))
            if key in excluded:
                continue
            serialized = public_item(document, "article", manual=True)
            item_url = _normalize_internal_url(serialized["url"]) if serialized else None
            if serialized and item_url not in used_urls:
                manual_items.append(serialized)
                excluded.add(key)
                used_urls.add(item_url)
            if len(manual_items) >= effective_limit:
                break

    candidates: list[dict[str, Any]] = []
    if len(manual_items) < effective_limit:
        for result_type in result_types:
            collection_name = RESULT_COLLECTIONS[result_type]
            documents = await _candidate_documents(
                db, source, content_type, result_type, excluded_by_type[result_type],
                service_show_paths,
            )
            for document in documents:
                item_id = str(document.get("_id") or document.get("id") or "")
                key = (collection_name, item_id)
                item_url = _url(document, result_type)
                canonical_url = _normalize_internal_url(item_url)
                if (
                    not item_id or key in excluded or not canonical_url
                    or canonical_url in used_urls or canonical_url in visible_urls
                ):
                    continue
                candidates.append({**document, "_recommendation_type": result_type})

    items = list(manual_items)
    slots = effective_limit - len(items)
    if slots <= 0:
        return {**base, "enabled": True, "items": items}

    day = rotation_day or datetime.now(MOSCOW_TZ).date().isoformat()
    related = [item for item in candidates if _is_related(source, content_type, item)]
    unrelated = [item for item in candidates if not _is_related(source, content_type, item)]
    related_target = max(0, slots - 1)
    selected = daily_order(related, content_type, source_id, day, "related")[:related_target]
    selected_keys = {
        (str(item.get("_recommendation_type")), str(item.get("_id") or item.get("id"))) for item in selected
    }

    discovery_pool = daily_order(unrelated, content_type, source_id, day, "discovery")
    if not discovery_pool:
        discovery_pool = [
            item for item in daily_order(related, content_type, source_id, day, "discovery")
            if (str(item.get("_recommendation_type")), str(item.get("_id") or item.get("id"))) not in selected_keys
        ]
    if discovery_pool:
        selected.append(discovery_pool[0])
        selected_keys.add((
            str(discovery_pool[0].get("_recommendation_type")),
            str(discovery_pool[0].get("_id") or discovery_pool[0].get("id")),
        ))

    if len(selected) < slots:
        remaining = [
            item for item in daily_order(candidates, content_type, source_id, day, "fill")
            if (str(item.get("_recommendation_type")), str(item.get("_id") or item.get("id"))) not in selected_keys
        ]
        selected.extend(remaining[:slots - len(selected)])

    for candidate in selected:
        serialized = public_item(candidate, str(candidate["_recommendation_type"]))
        canonical_url = _normalize_internal_url(serialized["url"]) if serialized else None
        if serialized and canonical_url not in used_urls:
            items.append(serialized)
            used_urls.add(canonical_url)
        if len(items) >= effective_limit:
            break

    return {**base, "enabled": True, "items": items}
