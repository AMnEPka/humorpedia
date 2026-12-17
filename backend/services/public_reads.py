"""Reuse the existing anonymous API DTOs for HTML; no duplicate catalog queries."""
import inspect
from fastapi import HTTPException
from fastapi.params import Param
from starlette.requests import Request
from utils.database import scoped_read_database


def readers():
    from routes import cities, content_people, content_teams, content_shows, content_articles, content_news, content_quizzes, content_search, content_kvn, competitions
    return {
        "people": content_people.list_people, "teams": content_teams.list_teams,
        "shows": content_shows.list_shows, "articles": content_articles.list_articles,
        "news": content_news.list_news, "quizzes": content_quizzes.list_quizzes,
        "cities": cities.list_cities, "search": content_search.search_all,
        "tags": content_search.search_by_tag, "jury": content_kvn.get_kvn_jury_stats,
        "team_participations": competitions.team_participations,
    }


async def invoke_public_read(database, name, **parameters):
    if name == "news" and parameters.pop("homepage", False):
        # Главная сортирует по видимой дате публикации ДО лимита. Общий API не меняется.
        from services.homepage import CARD_FIELDS
        pipeline = [
            {"$match": {"status": "published"}},
            {"$addFields": {"_home_date": {"$convert": {"input": "$published_at", "to": "date", "onError": None, "onNull": None}}}},
            {"$sort": {"_home_date": -1, "_id": 1}},
            {"$limit": min(10, max(1, parameters.get("limit", 10)))},
            {"$project": CARD_FIELDS},
        ]
        cursor = await database.news.aggregate(pipeline)
        return {"items": await cursor.to_list(10)}
    # Internal reads reuse the handler under HTTP-only rate-limit wrappers.
    # A fabricated shared client must never consume a visitor's HTTP quota.
    function = inspect.unwrap(readers()[name])
    anonymous = Request({"type":"http", "http_version":"1.1", "method":"GET", "scheme":"https", "path":"/", "raw_path":b"/", "query_string":b"", "headers":[], "client":None, "server":("public-read.invalid",443)})
    arguments = {}
    for key, parameter in inspect.signature(function).parameters.items():
        if key == "request": arguments[key] = anonymous
        elif key in parameters: arguments[key] = parameters[key]
        elif isinstance(parameter.default, Param): arguments[key] = parameter.default.default
        elif parameter.default is not inspect.Parameter.empty: arguments[key] = parameter.default
        else: raise ValueError("Missing public read parameter: " + key)
    with scoped_read_database(database):
        return await function(**arguments)


async def read_directory(database, kind, *, page=1, category="kvn", parameters=None):
    parameters = parameters or {}
    size = 12 if kind in {"articles", "news", "shows", "quizzes"} else 24
    arguments = {"skip": (page - 1) * size, "limit": size}
    for key in ["city", "role", "team", "show", "league", "letter"]:
        if parameters.get(key): arguments[key] = parameters[key][:100]
    search = parameters.get("q") or (parameters.get("search") if kind == "cities" else None)
    if search: arguments["search"] = search[:200]
    if kind in {"people", "teams", "shows"}:
        # API без sort сохраняет прежний алфавит; у сайта свой default.
        sort = parameters.get("sort") or "popular"
        if sort not in {"popular", "alphabet"}:
            raise HTTPException(404, "Invalid catalog sorting")
        if sort == "popular": arguments["sort"] = sort
    elif parameters.get("sort"): arguments["sort"] = parameters["sort"]
    if parameters.get("year"):
        try: arguments["year"] = int(parameters["year"])
        except ValueError as exc: raise HTTPException(404, "Invalid catalog year") from exc
    if kind == "articles": arguments["sort"] = "-published_at"
    if kind == "shows": arguments["include_children"] = False
    if kind == "cities":
        from models.base import ContentStatus
        arguments["status"] = ContentStatus.PUBLISHED
    if kind == "teams": arguments["team_type"] = category
    return await invoke_public_read(database, kind, **arguments)
