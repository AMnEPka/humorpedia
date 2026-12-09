"""
Проверки авторизации, не требующие MongoDB.

Главный тест обходит ВСЕ маршруты приложения: любой изменяющий запрос к /api без токена
должен получать 401/403. Новый эндпоинт без защиты уронит этот тест.
"""
from datetime import datetime, timedelta, timezone
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import bcrypt
import httpx
import jwt
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from server import app
from routes import auth as auth_routes, comments as comment_routes, polls as poll_routes, users as user_routes
from utils import auth, database
from utils.auth import create_token, SAFE_METHODS

# Изменяющие запросы, которые намеренно доступны без токена
PUBLIC_WRITE_ROUTES = {
    ("POST", "/api/auth/login"),
    ("POST", "/api/auth/refresh"),   # сам проверяет токен из заголовка
    ("PUT", "/api/ratings/{entity_type}/{entity_id}"),
    ("POST", "/api/polls/home/{poll_id}/vote"),  # requires a signed browser cookie
    ("DELETE", "/api/polls/home/{poll_id}/vote"),
    ("POST", "/api/correction-suggestions"),
}

# Чтение, закрытое авторизацией
PROTECTED_READ_ROUTES = [
    "/api/mongo/collections",
    "/api/mongo/stats",
    "/api/users",
    "/api/users/some-id",
    "/api/media",
    "/api/media/browse",
    "/api/correction-suggestions",
    "/api/show-episodes/drafts",
    "/api/cache/stats",
    "/api/auth/me",
    "/api/polls",
    "/api/polls/some-id/edit",
    "/api/related-news/settings",
    "/api/recommendations/settings",
]


def _fill_path(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x", path)


def _write_routes():
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api"):
            continue
        for method in sorted(route.methods - SAFE_METHODS):
            if (method, route.path) not in PUBLIC_WRITE_ROUTES:
                yield method, route.path


@pytest.fixture(autouse=True)
def isolated_cache_database(monkeypatch):
    # The real cache middleware still calls get_db before rejecting a write.
    # Auth-only tests must not create a client on TestClient temporary loops.
    previous_client = database._client
    async def cache_db():
        return SimpleNamespace(cache_meta=SimpleNamespace(find_one=AsyncMock(return_value=None)))
    monkeypatch.setattr("server.get_db", cache_db)
    yield
    assert database._client is previous_client


@pytest.fixture(scope="module")
def client():
    # Без контекстного менеджера lifespan не запускается — БД не нужна
    return TestClient(app, raise_server_exceptions=False)


def test_write_routes_exist():
    assert len(list(_write_routes())) > 50


@pytest.mark.parametrize("method,path", list(_write_routes()))
def test_write_route_requires_auth(client, method, path):
    response = client.request(method, _fill_path(path), json={})
    assert response.status_code in (401, 403), f"{method} {path} → {response.status_code}"


@pytest.mark.parametrize("path", PROTECTED_READ_ROUTES)
def test_protected_read_requires_auth(client, path):
    response = client.get(path)
    assert response.status_code in (401, 403), f"GET {path} → {response.status_code}"


def test_forged_token_rejected(client):
    forged = jwt.encode({"sub": "someone", "role": "admin"}, "wrong-secret", algorithm="HS256")
    response = client.post("/api/content/people", json={}, headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401


def test_authenticated_get_response_is_not_browser_cached(client):
    response = client.get("/api/health", headers={"Authorization": "Bearer opaque"})

    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"


def test_anonymous_public_get_keeps_short_cache(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=60, stale-while-revalidate=300"


@pytest.mark.parametrize("path,time_before_midnight,elapsed,expected", [
    ("/api/content/teams?sort=popular", 540, 0, "public, max-age=60, stale-while-revalidate=300"),
    ("/api/content/teams?sort=popular", 180, 2, "public, max-age=60, stale-while-revalidate=118"),
    ("/api/content/people?sort=popular", 28, 1, "public, max-age=27, must-revalidate"),
    ("/api/content/shows?sort=popular", 1, 2, "public, max-age=0, must-revalidate"),
    ("/api/content/teams", 28, 1, "public, max-age=60, stale-while-revalidate=300"),
])
def test_public_popular_catalog_http_cache_expires_at_moscow_midnight(
    monkeypatch, path, time_before_midnight, elapsed, expected,
):
    import server
    from fastapi import FastAPI
    from starlette.responses import PlainTextResponse

    midnight = datetime(2026, 12, 9, 21, 0, tzinfo=timezone.utc)
    start = midnight - timedelta(seconds=time_before_midnight)
    current = start

    class ControlledDateTime(datetime):
        @classmethod
        def now(cls, tz):
            return current.astimezone(tz)

    fixture_app = FastAPI()

    @fixture_app.get("/api/content/{kind}")
    async def catalog(kind: str):
        nonlocal current
        current = start + timedelta(seconds=elapsed)
        return PlainTextResponse(kind)

    # raising=False lets this regression exercise the old middleware too.
    monkeypatch.setattr(server, "datetime", ControlledDateTime, raising=False)
    fixture_app.add_middleware(server.CacheControlMiddleware)
    response = TestClient(fixture_app).get(path)
    assert response.status_code == 200
    assert response.headers["cache-control"] == expected


# ─── Роли (БД подменяется) ─────────────────────────────────────────────────────

class _FakeUsers:
    def __init__(self, users):
        self._users = {u["_id"]: u for u in users}
        self.update_one = AsyncMock()

    async def find_one(self, query, *args, **kwargs):
        return next((user for user in self._users.values() if all(user.get(key) == value for key, value in query.items())), None)


class _FakeDb:
    def __init__(self, users):
        self.users = _FakeUsers(users)


@pytest.fixture
def fake_users(monkeypatch):
    users = [
        {"_id": "u-admin", "role": "admin"},
        {"_id": "u-editor", "role": "editor"},
        {"_id": "u-moderator", "role": "moderator"},
        {"_id": "u-user", "role": "user"},
        {"_id": "u-banned", "role": "admin", "banned": True},
    ]

    async def fake_get_db():
        return _FakeDb(users)

    monkeypatch.setattr(auth, "get_db", fake_get_db)


def _headers(user_id, role="admin"):
    token, _ = create_token(user_id, role)
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("user_id,expected", [
    ("u-user", 401),
    ("u-moderator", 403),
    ("u-banned", 401),
])
def test_content_write_denied_for_non_editors(client, fake_users, user_id, expected):
    response = client.post("/api/content/people", json={}, headers=_headers(user_id))
    assert response.status_code == expected


@pytest.mark.parametrize("user_id", ["u-admin", "u-editor"])
def test_content_write_allowed_for_editors(client, fake_users, user_id):
    # Пустое тело → 422: авторизация пройдена, дальше сработала валидация
    response = client.post("/api/content/people", json={}, headers=_headers(user_id))
    assert response.status_code == 422


@pytest.mark.parametrize("user_id,expected", [
    ("u-editor", 403),
    ("u-admin", 422),
])
def test_mongo_admin_only(client, fake_users, user_id, expected):
    response = client.post("/api/mongo/export", json={}, headers=_headers(user_id))
    assert response.status_code == expected


def test_validation_error_does_not_echo_body(client, fake_users):
    response = client.post(
        "/api/content/people",
        json={"password": "secret-value"},
        headers=_headers("u-admin"),
    )
    assert response.status_code == 422
    assert "secret-value" not in response.text


@pytest.mark.parametrize("method,path", [
    ("POST", "/api/auth/register"),
    ("GET", "/api/auth/vk"),
    ("GET", "/api/auth/vk/callback?code=disabled"),
    ("GET", "/api/auth/yandex"),
    ("GET", "/api/auth/yandex/callback?code=disabled"),
    ("GET", "/api/comments?resource_type=article&resource_id=one"),
    ("GET", "/api/comments/recent"),
    ("POST", "/api/comments"),
    ("PUT", "/api/comments/one"),
    ("DELETE", "/api/comments/one"),
    ("POST", "/api/comments/one/like"),
    ("GET", "/api/comments/pending"),
    ("POST", "/api/comments/one/approve"),
    ("POST", "/api/comments/one/reject"),
])
def test_retired_community_routes_are_unavailable(client, monkeypatch, method, path):
    forbidden = AsyncMock(side_effect=AssertionError("Retired route attempted I/O"))
    monkeypatch.setattr(auth_routes, "get_db", forbidden)
    monkeypatch.setattr(comment_routes, "get_db", forbidden)
    monkeypatch.setattr(httpx, "AsyncClient", forbidden)
    response = client.request(method, path, json={})
    assert response.status_code in {404, 405}
    forbidden.assert_not_called()


@pytest.fixture
def login_users(monkeypatch):
    password_hash = bcrypt.hashpw(b"test-secret-password", bcrypt.gensalt(rounds=4)).decode()

    def user(role, account=None, **fields):
        account = account or role
        return {
            "_id": account, "username": account, "email": f"{account}@example.test",
            "role": role, "password_hash": password_hash, **fields,
        }

    db = _FakeDb([
        user("user", permissions=["vote", "comment"]),
        user("editor"),
        user("moderator"),
        user("admin"),
        user("admin", "inactive", active=False),
        user("admin", "banned", banned=True),
    ])
    get_db = AsyncMock(return_value=db)
    monkeypatch.setattr(auth, "get_db", get_db)
    monkeypatch.setattr(auth_routes, "get_db", get_db)
    monkeypatch.setattr(user_routes, "get_db", get_db)
    monkeypatch.setattr(poll_routes, "get_db", AsyncMock(side_effect=AssertionError("Rejected account queried polls")))
    return db.users


def _login(client, account):
    return client.post("/api/auth/login", json={
        "email": f"{account}@example.test", "password": "test-secret-password",
    })


@pytest.mark.parametrize(("account", "expected"), [("user", 401), ("inactive", 403), ("banned", 403)])
def test_unavailable_accounts_cannot_login(client, login_users, account, expected):
    response = _login(client, account)
    assert response.status_code == expected
    assert "access_token" not in response.json()
    login_users.update_one.assert_not_awaited()


def test_editor_login_me_and_refresh_accept_role_authorized_credentials(client, login_users):
    login = _login(client, "editor")
    assert login.status_code == 200
    assert login.json()["user"]["role"] == "editor"
    assert "password_hash" not in login.json()["user"]
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["role"] == "editor"
    assert me.headers["cache-control"] == "private, no-store"
    refresh = client.post("/api/auth/refresh", headers=headers)
    assert refresh.status_code == 200
    assert auth.verify_token(refresh.json()["access_token"])["role"] == "editor"


def test_expired_staff_token_refreshes_with_the_current_database_role(client, login_users):
    token = jwt.encode({
        "sub": "editor", "role": "moderator", "exp": datetime.now(timezone.utc) - timedelta(hours=1),
    }, auth.JWT_SECRET, algorithm=auth.JWT_ALGORITHM)
    refresh = client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {token}"})
    assert refresh.status_code == 200
    assert auth.verify_token(refresh.json()["access_token"])["role"] == "editor"


@pytest.mark.parametrize(("account", "issued_role"), [
    ("user", "user"), ("editor", "user"), ("user", "editor"), ("inactive", "admin"), ("banned", "admin"),
])
def test_stale_or_disabled_session_cannot_read_profile_or_refresh(client, login_users, account, issued_role):
    headers = _headers(account, issued_role)
    assert client.get("/api/auth/me", headers=headers).status_code in {401, 403}
    assert client.post("/api/auth/refresh", headers=headers).status_code in {401, 403}


def test_legacy_member_token_cannot_modify_profile_or_vote_as_an_account(client, login_users):
    headers = _headers("user", "user")
    assert client.put("/api/users/me", json={"username": "changed"}, headers=headers).status_code in {401, 403, 404}
    assert client.post("/api/polls/poll-demo/vote", json={"option_id": "yes"}, headers=headers).status_code == 401
    login_users.update_one.assert_not_awaited()


def test_user_id_routes_remain_admin_only_and_no_longer_resolve_self_profile(client, login_users):
    editor = _headers("editor", "editor")
    admin = _headers("admin", "admin")
    assert client.get("/api/users/editor", headers=editor).status_code == 403
    response = client.get("/api/users/editor", headers=admin)
    assert response.status_code == 200 and response.json()["_id"] == "editor"

    assert client.put("/api/users/me", json={"username": "changed"}, headers=editor).status_code == 403
    assert client.put("/api/users/me", json={"username": "changed"}, headers=admin).status_code == 404
    login_users.update_one.assert_not_awaited()
