from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from routes import recommendations as routes
from test_recommendations import _Db
from utils.auth import require_admin


def _client(monkeypatch, db, authorized=True):
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")
    if authorized:
        app.dependency_overrides[require_admin] = lambda: {"role": "admin"}

    async def get_db():
        return db

    monkeypatch.setattr(routes, "get_db", get_db)
    return TestClient(app)


@pytest.mark.parametrize(("method", "path"), [
    ("GET", "/api/recommendations/settings"),
    ("GET", "/api/recommendations/pages?content_type=article&search=page"),
    ("PUT", "/api/recommendations/settings"),
])
def test_recommendation_administration_requires_auth_before_body_validation(monkeypatch, method, path):
    response = _client(monkeypatch, _Db(), authorized=False).request(method, path)
    assert response.status_code == 401


def test_settings_api_old_put_keeps_editorial_refs_and_returns_current_names(monkeypatch):
    db = _Db(
        site_settings=[{
            "_id": "recommendations", "excluded_items": [{"type": "article", "id": "blocked"}],
            "pinned_item": {"type": "person", "id": "pinned"},
        }],
        articles=[{"_id": "blocked", "slug": "blocked", "title": "Запрещённая статья"}],
        people=[{"_id": "pinned", "slug": "pinned", "title": "Закреплённый человек"}],
    )
    client = _client(monkeypatch, db)
    response = client.put("/api/recommendations/settings", json={"max_items": 4})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    result = response.json()
    assert result["max_items"] == 4
    assert result["excluded_items"][0]["title"] == "Запрещённая статья"
    assert result["pinned_item"]["title"] == "Закреплённый человек"
    assert client.get("/api/recommendations/settings").json() == result

    response = client.put("/api/recommendations/settings", json={"excluded_items": [], "pinned_item": None})
    assert response.json()["excluded_items"] == []
    assert response.json()["pinned_item"] is None


def test_admin_search_returns_selectable_refs_and_validates_type(monkeypatch):
    client = _client(monkeypatch, _Db(articles=[{
        "_id": "article", "slug": "article", "title": "НГУ (2-й состав)",
    }]))
    response = client.get("/api/recommendations/pages", params={"content_type": "article", "search": "НГУ (2"})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    assert [(item["type"], item["id"], item["url"]) for item in response.json()["items"]] == [
        ("article", "article", "/articles/article"),
    ]
    assert client.get("/api/recommendations/pages", params={"content_type": "unknown", "search": "НГУ"}).status_code == 422


def test_person_category_is_distinct_from_editorial_title(monkeypatch):
    client = _client(monkeypatch, _Db(people=[{
        "_id": "p", "slug": "portrait", "title": "Человек в кадре", "status": "published",
    }]))
    item = client.get("/api/recommendations/pages", params={
        "content_type": "person", "search": "Человек",
    }).json()["items"][0]
    assert item["type_label"] == "Персона"
    assert item["title"] == "Человек в кадре"
    assert item["url"] == "/people/portrait"

    async def recommendations(*_args):
        return {"items": [dict(item, type_label="Человек")]}

    monkeypatch.setattr(routes, "recommendations_for", recommendations)
    public = client.get("/api/recommendations", params={"content_type": "show", "content_id": "s"})
    assert public.json()["items"] == [item]
