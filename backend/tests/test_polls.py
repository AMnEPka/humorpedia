import asyncio
import pytest
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from models.poll import PollCreate
from models.modules import PageModule
from services.polls import home_poll, poll_for_public, record_vote, retract_vote, serialize_poll


POLL = {
    "_id": "p1",
    "question": "Кто победит?",
    "status": "published",
    "options": [
        {"id": "a", "text": "Первый", "historical_votes": 3},
        {"id": "b", "text": "Второй", "historical_votes": 1},
    ],
}


def test_poll_model_strips_and_rejects_duplicate_options():
    poll = PollCreate(question="  Кто победит?  ", options=[{"id": "a", "text": "  Первый  "}, {"id": "b", "text": "Второй"}])
    assert poll.question == "Кто победит?"
    assert poll.options[0].text == "Первый"
    with pytest.raises(ValueError):
        PollCreate(question="Вопрос", options=[{"id": "a", "text": "Да"}, {"id": "b", "text": " да "}])


def test_poll_module_requires_poll_id():
    with pytest.raises(ValueError):
        PageModule(type="poll", data={})
    assert PageModule(type="poll", data={"poll_id": "p1"}).data["poll_id"] == "p1"


def test_results_combine_historical_and_live_votes():
    result = serialize_poll(POLL, {"a": 1, "b": 3}, selected_option_id="b", reveal_results=True)
    assert result["total_votes"] == 8
    assert result["options"] == [
        {"id": "a", "text": "Первый", "votes": 4, "percent": 50.0},
        {"id": "b", "text": "Второй", "votes": 4, "percent": 50.0},
    ]


def test_results_are_hidden_before_vote():
    result = serialize_poll(POLL, {}, reveal_results=False)
    assert result["total_votes"] is None
    assert "votes" not in result["options"][0]
    assert "percent" not in result["options"][0]


class _Aggregate:
    def __init__(self, rows):
        self.rows = rows

    async def to_list(self, _limit):
        return self.rows


class _PollVotes:
    def __init__(self):
        self.docs = {}
        self.delete_queries = []

    async def insert_one(self, doc):
        if doc["_id"] in self.docs:
            raise DuplicateKeyError("duplicate")
        self.docs[doc["_id"]] = doc

    async def aggregate(self, pipeline):
        counts = {}
        poll_id = pipeline[0]["$match"]["poll_id"]
        for doc in self.docs.values():
            if doc["poll_id"] != poll_id:
                continue
            counts[doc["option_id"]] = counts.get(doc["option_id"], 0) + 1
        return _Aggregate([{"_id": key, "count": value} for key, value in counts.items()])

    async def find_one(self, query):
        return next((doc for doc in self.docs.values() if all(doc.get(key) == value for key, value in query.items())), None)

    async def delete_one(self, query):
        self.delete_queries.append(query)
        for doc_id, doc in self.docs.items():
            if all(doc.get(key) == value for key, value in query.items()):
                del self.docs[doc_id]
                return


class _Polls:
    def __init__(self, poll):
        self.documents = poll if isinstance(poll, list) else [poll]
        self.poll = self.documents[0]

    async def find_one(self, query, sort=None):
        for poll in sorted(self.documents, key=lambda row: (row.get("created_at", ""), row["_id"]), reverse=True):
            def matches(key, expected):
                if key.startswith("options."):
                    return (len(poll["options"]) > int(key.split(".")[1])) == expected["$exists"]
                if isinstance(expected, dict):
                    return poll.get(key) != expected["$ne"]
                return poll.get(key) == expected
            if all(matches(key, expected) for key, expected in query.items()):
                return poll
        return None


class _SiteSettings:
    def __init__(self, settings):
        self.settings = settings

    async def find_one(self, query):
        assert query == {"_id": "homepage"}
        return self.settings


class _Db:
    def __init__(self, poll=POLL, settings=None):
        self.polls = _Polls(poll)
        self.poll_votes = _PollVotes()
        self.site_settings = _SiteSettings(settings)


def test_vote_is_inserted_once_and_repeat_is_rejected():
    db = _Db()
    result = asyncio.run(record_vote(db, "p1", "u1", "a"))
    assert result["selected_option_id"] == "a"
    assert result["total_votes"] == 5
    with pytest.raises(HTTPException) as error:
        asyncio.run(record_vote(db, "p1", "u1", "b"))
    assert error.value.status_code == 409


def test_draft_poll_does_not_accept_vote():
    db = _Db({**POLL, "status": "draft"})
    with pytest.raises(HTTPException) as error:
        asyncio.run(record_vote(db, "p1", "u1", "a"))
    assert error.value.status_code == 404


def test_archive_poll_reveals_only_historical_results_without_identity_reads():
    from services.polls import poll_for_public
    db = _Db({**POLL, 'archive_mode': True})
    result = asyncio.run(poll_for_public(db, 'p1', 'u1'))
    assert result['archive_mode'] is True
    assert result['can_vote'] is False
    assert result['results_visible'] is True
    assert result['selected_option_id'] is None
    assert result['total_votes'] == 4
    assert result['options'][0]['percent'] == 75.0


def test_archive_poll_rejects_authenticated_votes_before_any_write():
    db = _Db({**POLL, 'archive_mode': True})
    with pytest.raises(HTTPException) as error:
        asyncio.run(record_vote(db, 'p1', 'u1', 'a'))
    assert error.value.status_code == 409
    assert db.poll_votes.docs == {}


def test_archive_flag_survives_poll_model_without_becoming_an_editable_switch():
    from models.poll import Poll, PollUpdate
    assert Poll(**POLL, archive_mode=True).model_dump()['archive_mode'] is True
    assert 'archive_mode' not in PollUpdate(archive_mode=False).model_dump(exclude_unset=True)


def test_retract_vote_matches_the_public_identity_and_hides_results_on_repeat():
    db = _Db({**POLL, "show_results_before_vote": True})
    db.poll_votes.docs = {
        "imported-u1": {"_id": "imported-u1", "poll_id": "p1", "user_id": "u1", "option_id": "a"},
        "p1:u2": {"_id": "p1:u2", "poll_id": "p1", "user_id": "u2", "option_id": "b"},
        "p2:u1": {"_id": "p2:u1", "poll_id": "p2", "user_id": "u1", "option_id": "a"},
    }

    result = asyncio.run(retract_vote(db, "p1", "u1"))
    repeated = asyncio.run(retract_vote(db, "p1", "u1"))
    assert result == repeated
    assert result["can_vote"] is True
    assert result["selected_option_id"] is None
    assert result["results_visible"] is False
    assert result["total_votes"] is None
    assert result["options"] == [{"id": "a", "text": "Первый"}, {"id": "b", "text": "Второй"}]
    assert set(db.poll_votes.docs) == {"p1:u2", "p2:u1"}
    assert db.poll_votes.delete_queries == [{"poll_id": "p1", "user_id": "u1"}] * 2
    assert db.polls.poll["options"] == POLL["options"]

    voted_again = asyncio.run(record_vote(db, "p1", "u1", "b"))
    assert voted_again["selected_option_id"] == "b"
    assert voted_again["total_votes"] == 6


@pytest.mark.parametrize(("changes", "status"), [
    ({"status": "draft"}, 404), ({"status": "archived"}, 404), ({"archive_mode": True}, 409),
])
def test_retract_vote_rejects_closed_polls_without_deleting(changes, status):
    db = _Db({**POLL, **changes})
    with pytest.raises(HTTPException) as error:
        asyncio.run(retract_vote(db, "p1", "u1"))
    assert error.value.status_code == status
    assert db.poll_votes.delete_queries == []


def test_published_closed_poll_exposes_live_and_historic_votes_without_writes():
    db = _Db({**POLL, "voting_closed": True})
    db.poll_votes.docs = {"p1:u1": {"_id": "p1:u1", "poll_id": "p1", "user_id": "u1", "option_id": "b"}}
    result = asyncio.run(poll_for_public(db, "p1"))
    assert result["voting_closed"] is True and result["archive_mode"] is False
    assert result["results_visible"] is True and result["can_vote"] is False
    assert result["total_votes"] == 5
    assert [option["votes"] for option in result["options"]] == [3, 2]
    assert result["selected_option_id"] is None
    assert asyncio.run(poll_for_public(db, "p1", "u1"))["selected_option_id"] == "b"

    for operation in [record_vote(db, "p1", "u2", "a"), retract_vote(db, "p1", "u1")]:
        with pytest.raises(HTTPException) as error:
            asyncio.run(operation)
        assert error.value.status_code == 409
    assert set(db.poll_votes.docs) == {"p1:u1"} and db.poll_votes.delete_queries == []


@pytest.mark.parametrize(("settings", "expected"), [
    (None, "p2"),
    ({"cards": [{"kind": "poll", "mode": "manual", "selected_id": "p1"}]}, "p1"),
    ({"cards": [{"kind": "poll", "mode": "manual", "selected_id": "missing"}]}, None),
    ({"cards": [{"kind": "poll", "mode": "manual", "selected_id": "p3"}]}, None),
    ({"cards": [{"kind": "poll", "enabled": False}]}, None),
    ({"cards": []}, None),
    ({"random_enabled": False}, None),
])
def test_home_poll_follows_current_card_settings_without_falling_back_from_manual_selection(settings, expected):
    polls = [{**POLL, "show_on_home": True, "created_at": f"2026-01-0{day}", "_id": f"p{day}"}
             for day in range(1, 4)]
    polls[-1]["voting_closed"] = True
    dto = asyncio.run(home_poll(_Db(polls, settings), None))
    assert (dto["id"] if dto else None) == expected


def test_home_writes_require_the_selected_poll_but_other_open_polls_still_work_directly():
    first = {**POLL, "show_on_home": True}
    second = {**first, "_id": "p2"}
    settings = {"cards": [{"kind": "poll", "mode": "manual", "selected_id": "p1"}]}
    db = _Db([first, second], settings)
    assert asyncio.run(record_vote(db, "p1", "visitor", "a", home=True))["id"] == "p1"
    for operation in [record_vote(db, "p2", "visitor", "a", home=True), retract_vote(db, "p2", "visitor", home=True)]:
        with pytest.raises(HTTPException) as error:
            asyncio.run(operation)
        assert error.value.status_code == 404
    assert db.poll_votes.delete_queries == []
    assert asyncio.run(record_vote(db, "p2", "visitor", "b"))["selected_option_id"] == "b"

    settings["random_enabled"] = False
    with pytest.raises(HTTPException) as error:
        asyncio.run(retract_vote(db, "p1", "visitor", home=True))
    assert error.value.status_code == 404
    assert set(db.poll_votes.docs) == {"p1:visitor", "p2:visitor"}


def test_legacy_vote_routes_require_voting_permission_and_use_current_user(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routes import polls
    from utils.auth import get_current_user

    db = _Db()

    async def get_db():
        return db

    monkeypatch.setattr(polls, "get_db", get_db)
    app = FastAPI()
    app.include_router(polls.router)
    client = TestClient(app)
    assert client.post("/polls/p1/vote", json={"option_id": "a"}).status_code == 401
    assert client.delete("/polls/p1/vote").status_code == 401
    app.dependency_overrides[get_current_user] = lambda: {"_id": "u1", "permissions": []}
    assert client.post("/polls/p1/vote", json={"option_id": "a"}).status_code == 403
    assert client.delete("/polls/p1/vote").status_code == 403
    assert db.poll_votes.docs == {}
    assert db.poll_votes.delete_queries == []

    app.dependency_overrides[get_current_user] = lambda: {"_id": "u1", "permissions": ["vote"]}
    vote = client.post("/polls/p1/vote", json={"option_id": "a"})
    assert vote.status_code == 200
    assert db.poll_votes.docs["p1:u1"]["option_id"] == "a"
    assert client.get("/polls/p1").json()["selected_option_id"] == "a"
    response = client.delete("/polls/p1/vote")
    assert response.status_code == 200
    assert response.json()["selected_option_id"] is None
    assert response.headers["cache-control"] == "private, no-store"
    assert db.poll_votes.delete_queries == [{"poll_id": "p1", "user_id": "u1"}]


def test_home_poll_browser_session_can_only_see_and_change_its_own_vote(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routes import polls
    from utils.poll_visitor import COOKIE_NAME

    db = _Db({**POLL, "show_on_home": True, "show_results_before_vote": True})

    async def get_db():
        return db

    monkeypatch.setattr(polls, "get_db", get_db)
    monkeypatch.setenv("ENVIRONMENT", "development")
    app = FastAPI()
    app.include_router(polls.router, prefix="/api")
    headers = {"X-Humorpedia-Poll": "home", "Sec-Fetch-Site": "same-origin"}
    target = "/api/polls/home/p1/vote"
    alice, bob = TestClient(app), TestClient(app)
    assert alice.post(target, json={"option_id": "a"}, headers=headers).status_code == 401
    assert "set-cookie" not in alice.get("/api/polls/home").headers
    assert "set-cookie" not in alice.get("/api/polls/home", headers={**headers, "Sec-Fetch-Site": "cross-site"}).headers
    welcome = alice.get("/api/polls/home", headers=headers)
    assert welcome.headers["cache-control"] == "private, no-store"
    assert "HttpOnly" in welcome.headers["set-cookie"] and "SameSite=strict" in welcome.headers["set-cookie"]
    assert welcome.json()["results_visible"] is False
    assert alice.get("/api/polls/p1").json()["results_visible"] is False
    assert alice.post(target, json={"option_id": "a"}).status_code == 403
    assert alice.post(target, json={"option_id": "a"}, headers={**headers, "Sec-Fetch-Site": "same-site"}).status_code == 403
    forged = TestClient(app, cookies={COOKIE_NAME: "a" * 43 + "." + "0" * 64})
    assert forged.post(target, json={"option_id": "a"}, headers=headers).status_code == 401
    vote = alice.post(target, json={"option_id": "a"}, headers=headers)
    assert vote.json()["selected_option_id"] == "a" and vote.json()["total_votes"] == 5
    assert alice.post(target, json={"option_id": "b"}, headers=headers).status_code == 409
    assert alice.get("/api/polls/home", headers=headers).json()["selected_option_id"] == "a"
    assert bob.get("/api/polls/home", headers=headers).json()["results_visible"] is False
    assert bob.delete(target, headers=headers).json()["total_votes"] is None
    assert alice.get("/api/polls/home", headers=headers).json()["selected_option_id"] == "a"
    assert alice.delete(target, headers=headers).json()["results_visible"] is False
    assert alice.post(target, json={"option_id": "b"}, headers=headers).json()["selected_option_id"] == "b"


STANDALONE_HEADERS = {"X-Humorpedia-Poll": "standalone", "Sec-Fetch-Site": "same-origin"}
HOME_HEADERS = {"X-Humorpedia-Poll": "home", "Sec-Fetch-Site": "same-origin"}
STANDALONE_POLL = "/api/polls/p1"
STANDALONE_VOTE = STANDALONE_POLL + "/vote"


def _poll_app(monkeypatch, poll):
    from fastapi import FastAPI
    from routes import polls

    db = _Db(poll)

    async def get_db():
        return db

    monkeypatch.setattr(polls, "get_db", get_db)
    monkeypatch.setenv("ENVIRONMENT", "development")
    polls.limiter.reset()
    app = FastAPI()
    app.include_router(polls.router, prefix="/api")
    return app, db


def test_standalone_browser_sees_results_only_while_its_vote_is_recorded(monkeypatch):
    from fastapi.testclient import TestClient

    app, db = _poll_app(monkeypatch, {**POLL, "show_results_before_vote": True})
    alice, bob = TestClient(app, headers=STANDALONE_HEADERS), TestClient(app, headers=STANDALONE_HEADERS)
    initial = alice.get(STANDALONE_POLL)
    assert initial.headers["cache-control"] == "private, no-store"
    assert {"cookie", "authorization", "x-humorpedia-poll", "sec-fetch-site"} <= {
        value.strip().lower() for value in initial.headers["vary"].split(",")
    }
    cookie = initial.headers["set-cookie"]
    assert all(attribute in cookie for attribute in ("HttpOnly", "SameSite=strict", "Path=/api/polls"))
    hidden = initial.json()
    assert hidden["results_visible"] is False and hidden["total_votes"] is None
    assert hidden["options"] == [{"id": "a", "text": "Первый"}, {"id": "b", "text": "Второй"}]
    assert TestClient(app).get(STANDALONE_POLL).json() == hidden

    assert alice.post(STANDALONE_VOTE, json={"option_id": "missing"}).status_code == 422
    vote = alice.post(STANDALONE_VOTE, json={"option_id": "a"})
    assert vote.status_code == 200 and vote.headers["cache-control"] == "private, no-store"
    assert vote.json()["total_votes"] == 5 and vote.json()["selected_option_id"] == "a"
    assert alice.get(STANDALONE_POLL).json() == vote.json()
    assert alice.post(STANDALONE_VOTE, json={"option_id": "b"}).status_code == 409
    assert bob.get(STANDALONE_POLL).json() == hidden
    assert bob.delete(STANDALONE_VOTE).json() == hidden
    assert alice.get(STANDALONE_POLL).json() == vote.json()

    assert alice.delete(STANDALONE_VOTE).json() == hidden
    assert alice.get(STANDALONE_POLL).json() == hidden
    assert alice.delete(STANDALONE_VOTE).json() == hidden
    assert not db.poll_votes.docs
    again = alice.post(STANDALONE_VOTE, json={"option_id": "b"}).json()
    assert again["selected_option_id"] == "b" and again["total_votes"] == 5


def test_standalone_rejects_cross_site_requests_and_missing_or_forged_cookies(monkeypatch):
    from fastapi.testclient import TestClient
    from utils.poll_visitor import COOKIE_NAME

    app, db = _poll_app(monkeypatch, POLL)
    client = TestClient(app, headers=STANDALONE_HEADERS)
    assert client.post(STANDALONE_VOTE, json={"option_id": "a"}).status_code == 401
    assert client.get(STANDALONE_POLL).status_code == 200
    cross_site = {"Sec-Fetch-Site": "cross-site"}
    assert "set-cookie" not in client.get(STANDALONE_POLL, headers=cross_site).headers
    assert client.post(STANDALONE_VOTE, json={"option_id": "a"}, headers=cross_site).status_code == 403
    assert client.delete(STANDALONE_VOTE, headers={"Sec-Fetch-Site": "same-site"}).status_code == 403
    assert client.post(STANDALONE_VOTE, json={"option_id": "a"}, headers=HOME_HEADERS).status_code == 401
    forged = TestClient(app, headers=STANDALONE_HEADERS, cookies={COOKIE_NAME: "a" * 43 + "." + "0" * 64})
    assert forged.post(STANDALONE_VOTE, json={"option_id": "a"}).status_code == 401
    assert db.poll_votes.docs == {} and db.poll_votes.delete_queries == []
    assert client.post(STANDALONE_VOTE, json={"option_id": "a"}).status_code == 200
    hidden = client.get(STANDALONE_POLL, headers=cross_site)
    assert hidden.json()["results_visible"] is False and hidden.json()["selected_option_id"] is None


def test_standalone_archive_keeps_historical_votes_and_rejects_writes(monkeypatch):
    from fastapi.testclient import TestClient

    poll = {**POLL, "archive_mode": True, "options": [
        {"id": "a", "text": "Первый", "historical_votes": 17},
        {"id": "b", "text": "Второй", "historical_votes": 6},
    ]}
    app, db = _poll_app(monkeypatch, poll)
    client = TestClient(app, headers=STANDALONE_HEADERS)
    client.get("/api/polls/home", headers=HOME_HEADERS)
    response = client.get(STANDALONE_POLL)
    assert response.json()["total_votes"] == 23
    assert response.json()["results_visible"] is True and response.json()["can_vote"] is False
    assert client.post(STANDALONE_VOTE, json={"option_id": "a"}).status_code == 409
    assert client.delete(STANDALONE_VOTE).status_code == 409
    assert db.poll_votes.docs == {} and db.poll_votes.delete_queries == []


@pytest.mark.parametrize("has_wide_cookie", [False, True])
def test_home_cookie_migration_shares_the_same_vote_with_standalone(monkeypatch, has_wide_cookie):
    from fastapi.testclient import TestClient
    from secrets import token_urlsafe
    from utils.poll_visitor import COOKIE_NAME, _digest

    app, db = _poll_app(monkeypatch, {**POLL, "show_on_home": True})
    client = TestClient(app)
    legacy_token = token_urlsafe(32)
    legacy = f"{legacy_token}.{_digest('cookie', legacy_token)}"
    previous = TestClient(app, cookies={COOKIE_NAME: legacy})
    assert previous.post("/api/polls/home/p1/vote", json={"option_id": "a"}, headers=HOME_HEADERS).status_code == 200

    client.get(STANDALONE_POLL, headers=STANDALONE_HEADERS)
    if has_wide_cookie:
        wide = client.cookies.get(COOKIE_NAME)
        assert client.post(STANDALONE_VOTE, json={"option_id": "b"}, headers=STANDALONE_HEADERS).status_code == 200
    else:
        voter = _digest('voter', legacy_token)
        wide = f"{voter}.{_digest('identity-cookie', voter)}"
        client.cookies.clear()
    client.cookies.set(COOKIE_NAME, legacy, domain="testserver.local", path="/api/polls/home")

    session = client.get("/api/polls/home/session", headers=HOME_HEADERS)
    assert session.status_code == 204 and not session.content
    assert session.headers["cache-control"] == "private, no-store"
    assert client.cookies.get(COOKIE_NAME) == wide
    current = client.get(STANDALONE_POLL, headers=STANDALONE_HEADERS).json()
    assert current["selected_option_id"] == ("b" if has_wide_cookie else "a")
    assert current["total_votes"] == (6 if has_wide_cookie else 5)
    assert client.get("/api/polls/home", headers=HOME_HEADERS).json() == current
    assert client.post(STANDALONE_VOTE, json={"option_id": "b"}, headers=STANDALONE_HEADERS).status_code == 409
    assert client.delete(STANDALONE_VOTE, headers=STANDALONE_HEADERS).status_code == 200
    assert client.get("/api/polls/home", headers=HOME_HEADERS).json()["results_visible"] is False
    assert len(db.poll_votes.docs) == int(has_wide_cookie)


def test_current_poll_cookie_keeps_flags_and_is_not_renewed_on_get(monkeypatch):
    from fastapi.testclient import TestClient
    from utils.poll_visitor import COOKIE_NAME

    app, _ = _poll_app(monkeypatch, {**POLL, 'show_on_home': True})
    monkeypatch.setenv('ENVIRONMENT', 'production')
    client = TestClient(app, base_url='https://testserver')
    welcome = client.get(STANDALONE_POLL, headers=STANDALONE_HEADERS)
    assert welcome.status_code == 200
    cookie = welcome.headers['set-cookie']
    assert all(flag in cookie for flag in ('HttpOnly', 'Secure', 'SameSite=strict', 'Path=/api/polls'))
    identity = client.cookies.get(COOKIE_NAME)
    for url, headers in [(STANDALONE_POLL, STANDALONE_HEADERS), ('/api/polls/home', HOME_HEADERS)]:
        refresh = client.get(url, headers=headers)
        assert refresh.status_code == 200
        assert 'set-cookie' not in refresh.headers
        assert client.cookies.get(COOKIE_NAME) == identity


@pytest.mark.parametrize("changes,status", [({"show_on_home": False}, 404), ({"status": "draft"}, 404),
                                           ({"archive_mode": True}, 409), ({"options": []}, 404)])
def test_home_mutations_reject_unavailable_polls(changes, status):
    db = _Db({**POLL, "show_on_home": True, **changes})
    for operation in [record_vote(db, "p1", "visitor", "a", home=True), retract_vote(db, "p1", "visitor", home=True)]:
        with pytest.raises(HTTPException) as error:
            asyncio.run(operation)
        assert error.value.status_code == status
    assert db.poll_votes.docs == {} and db.poll_votes.delete_queries == []


def test_home_poll_settings_reject_archives_extra_options_and_early_results():
    from routes.polls import _validate_home_settings

    _validate_home_settings({**POLL, "show_on_home": True})
    for changes in [{"archive_mode": True}, {"voting_closed": True}, {"options": [{}] * 6}, {"show_results_before_vote": True}]:
        with pytest.raises(HTTPException) as error:
            _validate_home_settings({**POLL, "show_on_home": True, **changes})
        assert error.value.status_code == 422
