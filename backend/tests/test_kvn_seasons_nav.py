"""Навигация по сезонам сохраняет видимость и не загружает их содержимое."""
from copy import deepcopy
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes import content_kvn


def _matches(document, query):
    for key, expected in query.items():
        if key == "$and":
            if not all(_matches(document, part) for part in expected):
                return False
            continue
        actual = document
        for part in key.split("."):
            actual = actual.get(part) if isinstance(actual, dict) else None
        if isinstance(expected, dict):
            if "$ne" in expected and actual == expected["$ne"]:
                return False
            if "$type" in expected and expected["$type"] == "object" and not isinstance(actual, dict):
                return False
        elif actual != expected:
            return False
    return True


def _project(document, projection):
    if not any(projection.values()):
        return {key: deepcopy(value) for key, value in document.items() if key not in projection}
    result = {}
    for key, include in projection.items():
        if not include:
            continue
        value = document
        parts = key.split(".")
        for part in parts:
            if not isinstance(value, dict) or part not in value:
                break
            value = value[part]
        else:
            target = result
            for part in parts[:-1]:
                target = target.setdefault(part, {})
            target[parts[-1]] = deepcopy(value)
    return result


@pytest.fixture
def navigation(monkeypatch):
    parent = {"_id": "mongo-parent", "id": "league", "slug": "vul", "title": "Лига", "status": "published"}
    children = [
        {"id": "late", "slug": "last", "season_data": {"year": 2026}},
        {"id": "fallback", "slug": "vul-2021", "season_data": {}},
        {"id": "first", "slug": "vul-2014", "season_data": {"year": 2014}, "status": "draft"},
        {"id": "private", "slug": "vul-2020", "season_data": {"year": 2020}, "status": "archived"},
        {"id": "not-season", "slug": "rules-2015"},
        {"id": "no-year", "slug": "unknown", "season_data": {}},
    ]
    for child in children:
        child.update(parent_id="league", full_path="kvn/vul/" + child["slug"], title=child["slug"],
                     modules=[{"data": {"content": "Heavy HTML " * 500}}], editorial_notes="private notes")
        if child.get("season_data"):
            child["season_data"]["stages"] = [{"games": [{"teams": [{"name": "Heavy"}]}]}]
    state = SimpleNamespace(parent=parent, children=children, reads=[], role=None)

    class Cursor:
        def __init__(self, documents):
            self.documents = documents

        def sort(self, *_args):
            return self

        async def to_list(self, limit):
            return self.documents if limit is None else self.documents[:limit]

    class Collection:
        async def find_one(self, query, projection=None):
            if not _matches(state.parent, query):
                return None
            return _project(state.parent, projection) if projection else deepcopy(state.parent)

        def find(self, query, projection):
            state.reads.append((deepcopy(query), deepcopy(projection)))
            return Cursor([_project(child, projection) for child in state.children if _matches(child, query)])

    async def get_db():
        return SimpleNamespace(kvn=Collection())

    async def current_user(_request):
        return {"role": state.role} if state.role else None

    monkeypatch.setattr(content_kvn, "get_db", get_db)
    monkeypatch.setattr(content_kvn, "get_current_user", current_user)
    monkeypatch.setattr(content_kvn.cache_service, "kvn_children", {})
    app = FastAPI()
    app.include_router(content_kvn.router, prefix="/api")
    with TestClient(app) as client:
        state.client = client
        yield state


def test_compact_navigation_projects_only_link_fields_and_keeps_year_fallback(navigation):
    response = navigation.client.get("/api/content/kvn/vul/seasons-nav")
    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["year"] for item in body["items"]] == [2014, 2021, 2026]
    assert body["items"][1] == {"id": "fallback", "slug": "vul-2021", "full_path": "kvn/vul/vul-2021", "year": 2021}
    assert body["total"] == 3 and body["parent"] == "Лига"
    projection = navigation.reads[-1][1]
    assert projection == {"_id": 0, "id": 1, "slug": 1, "full_path": 1, "season_data.year": 1}
    assert "Heavy HTML" not in response.text and "private notes" not in response.text and "stages" not in response.text


@pytest.mark.parametrize("role", [None, "user", "moderator", "editor", "admin"])
def test_compact_navigation_respects_archives_without_hiding_drafts(navigation, role):
    navigation.role = role
    response = navigation.client.get("/api/content/kvn/vul/seasons-nav")
    assert response.status_code == 200, response.text
    expected = [2014, 2020, 2021, 2026] if role in ("editor", "admin") else [2014, 2021, 2026]
    assert [item["year"] for item in response.json()["items"]] == expected


def test_navigation_cache_is_separate_from_full_children_and_editors(navigation):
    compact = navigation.client.get("/api/content/kvn/vul/seasons-nav").json()
    full = navigation.client.get("/api/content/kvn/vul/children").json()
    assert len(full["items"]) == 5
    assert full["items"][0]["modules"] and full["items"][0]["season_data"]["stages"]
    assert navigation.client.get("/api/content/kvn/vul/seasons-nav").json() == compact
    navigation.role = "editor"
    assert len(navigation.client.get("/api/content/kvn/vul/seasons-nav").json()["items"]) == 4
    navigation.role = None
    assert navigation.client.get("/api/content/kvn/vul/seasons-nav").json() == compact
    navigation.parent["status"] = "archived"
    assert navigation.client.get("/api/content/kvn/vul/seasons-nav").status_code == 404
    navigation.role = "editor"
    assert navigation.client.get("/api/content/kvn/vul/seasons-nav").status_code == 200


def test_parent_without_id_cannot_list_unrelated_root_pages(navigation):
    navigation.parent.pop("id")
    navigation.children[0]["parent_id"] = None
    response = navigation.client.get("/api/content/kvn/vul/seasons-nav")
    assert response.status_code == 200, response.text
    assert response.json() == {"items": [], "total": 0, "parent": "Лига"}
    assert navigation.reads == []


def test_navigation_cache_namespace_cannot_collide_with_a_parent_slug(navigation):
    content_kvn.cache_service.kvn_children["seasons-nav:vul"] = {"items": [{"modules": ["Unrelated"]}]}
    response = navigation.client.get("/api/content/kvn/vul/seasons-nav")
    assert response.status_code == 200, response.text
    assert [item["year"] for item in response.json()["items"]] == [2014, 2021, 2026]
    assert "Unrelated" not in response.text


def test_navigation_does_not_truncate_after_the_old_children_limit(navigation):
    navigation.children = [dict(id=str(year), slug=f"season-{year}", parent_id="league",
                                season_data={"year": year}) for year in range(1900, 2005)]
    response = navigation.client.get("/api/content/kvn/vul/seasons-nav")
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 105
    assert [item["year"] for item in response.json()["items"]] == list(range(1900, 2005))
