"""Редакторская очередь главной: ни одна содержательная правка не публикуется автоматически."""
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from bson import ObjectId
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient
import pytest

from services import homepage_updates as service


def matches(row, query):
    for key, wanted in query.items():
        if key == "$or":
            if not any(matches(row, condition) for condition in wanted): return False
        elif key == "$and":
            if not all(matches(row, condition) for condition in wanted): return False
        elif isinstance(wanted, dict):
            actual = row.get(key)
            if "$in" in wanted and actual not in wanted["$in"]: return False
            if "$gte" in wanted and (actual is None or actual < wanted["$gte"]): return False
            if "$lte" in wanted and (actual is None or actual > wanted["$lte"]): return False
        elif row.get(key) != wanted:
            return False
    return True


class Cursor:
    def __init__(self, rows): self.rows = deepcopy(rows)
    def sort(self, fields, direction=None):
        for key, order in reversed(fields if isinstance(fields, list) else [(fields, direction)]):
            self.rows.sort(key=lambda row: str(row.get(key, "")), reverse=order == -1)
        return self
    def limit(self, count): self.rows = self.rows[:count]; return self
    async def to_list(self, count): return deepcopy(self.rows if count is None else self.rows[:count])


class Collection:
    def __init__(self, rows=()): self.rows = deepcopy(list(rows))
    def find(self, query, *args): return Cursor([row for row in self.rows if matches(row, query)])
    async def find_one(self, query, *args): return next((deepcopy(row) for row in self.rows if matches(row, query)), None)
    async def update_one(self, query, updates, upsert=False):
        row = next((row for row in self.rows if matches(row, query)), None)
        if row is None and upsert:
            row = deepcopy(updates.get("$setOnInsert", query)); self.rows.append(row)
        matched = row is not None
        if row is not None: row.update(deepcopy(updates.get("$set", {})))
        return SimpleNamespace(matched_count=int(matched), modified_count=int(matched))


class Database(dict):
    def __getitem__(self, key):
        if key not in self: self[key] = Collection()
        return super().__getitem__(key)
    def __getattr__(self, key): return self[key]


def page(page_id="p", **changes):
    return {"_id": page_id, "title": "Страница", "slug": page_id, "status": "published", "updated_at": datetime.now(timezone.utc).isoformat(),
            "modules": [{"id": "text", "type": "text_block", "visible": True, "title": "Биография", "data": {"content": "Прежний текст"}}], **changes}


async def approve(db, row, reason="Уточнена биография"):
    return await service.decide(db, row["_id"], expected_revision=row["revision"], decision="approve", reason=reason)


@pytest.mark.parametrize("kind", ["person", "team", "show", "kvn"])
def test_word_digit_new_section_and_publication_always_start_pending(kind):
    db = Database()
    before = page()
    after = deepcopy(before); after["modules"][0]["data"]["content"] = "Прежний текст 2"
    db[service.KINDS[kind]].rows = [after]
    row = asyncio.run(service.record_change(db, kind, before, after))
    assert row["status"] == "pending"
    assert row["changes"][0]["before"] == "Прежний текст"
    assert row["changes"][0]["after"] == "Прежний текст 2"
    assert asyncio.run(service.public_updates(db)) == []
    asyncio.run(approve(db, row))
    assert len(asyncio.run(service.public_updates(db))) == 1
    added = deepcopy(after)
    added["modules"].append({"id": "new", "type": "text_block", "title": "Новый раздел", "data": {"content": "Новый факт"}})
    assert asyncio.run(service.record_change(db, kind, after, added))["status"] == "pending"
    assert asyncio.run(service.record_change(db, kind, None, after))["status"] == "pending"
    draft = deepcopy(before); draft["status"] = "draft"
    assert asyncio.run(service.record_change(db, kind, draft, after))["status"] == "pending"


def test_formatting_technical_fields_and_hidden_content_do_not_create_candidates():
    db = Database()
    before = page()
    after = deepcopy(before)
    after.update(updated_at="2099-01-01", views=123, slug="new-url", seo={"title": "SEO"}, tags=["служебный"])
    after["modules"][0]["data"]["content"] = "<p>Прежний   <b>текст</b></p>"
    after["modules"].append({"id": "hidden", "visible": False, "type": "text_block", "data": {"content": "Черновой раздел"}})
    assert asyncio.run(service.record_change(db, "person", before, after)) is None
    assert db[service.COLLECTION].rows == []


@pytest.mark.parametrize("field", ["birth_date", "death_date", "occupation"])
def test_raw_bio_changes_include_a_single_digit(field):
    before = page(bio={field: "2001"})
    after = page(bio={field: "2002"})
    row = asyncio.run(service.record_change(Database(), "person", before, after))
    assert row["status"] == "pending"
    assert row["changes"][0]["before"] == "2001"
    assert row["changes"][0]["after"] == "2002"


def test_late_text_change_has_a_readable_excerpt_around_the_difference():
    before = page()
    before["modules"][0]["data"]["content"] = "Общий абзац. " * 500 + "Родился в 1986 году."
    after = deepcopy(before)
    after["modules"][0]["data"]["content"] = before["modules"][0]["data"]["content"].replace("1986", "1987")
    row = asyncio.run(service.record_change(Database(), "person", before, after))
    change = row["changes"][0]
    assert "1986" in change["before"] and "1987" in change["after"]
    assert '{"content"' not in change["before"] and len(change["before"]) <= 162


def test_approve_rejects_stale_or_tampered_revisions_but_public_events_survive_later_typos():
    db = Database(people=Collection([page()]))
    row = asyncio.run(service.create_manual_candidate(db, kind="person", slug="p", reason="Уточнена биография"))
    db.people.rows[0]["title"] = "Другая версия"
    with pytest.raises(HTTPException) as error: asyncio.run(approve(db, row))
    assert error.value.status_code == 409
    db.people.rows[0]["title"] = "Страница"
    approved = asyncio.run(approve(db, row))
    with pytest.raises(HTTPException) as error: asyncio.run(approve(db, row))
    assert error.value.status_code == 409
    db.people.rows[0]["title"] = "Поздняя опечатка"
    assert asyncio.run(service.public_updates(db))[0]["reason"] == "Уточнена биография"
    hidden = asyncio.run(service.decide(db, row["_id"], expected_revision=approved["revision"], decision="hide"))
    assert hidden["status"] == "hidden" and asyncio.run(service.public_updates(db)) == []


def test_original_date_idempotence_uniqueness_four_and_30_days_without_private_leaks():
    db = Database(people=Collection([page(str(index)) for index in range(7)]))
    now = datetime.now(timezone.utc)
    for index in range(7):
        at = now - timedelta(days=index if index < 6 else 31)
        row = asyncio.run(service.create_manual_candidate(db, kind="person", slug=str(index), reason=f"Правка {index}", changed_at=at.isoformat(), source_key=f"dec:{index}"))
        approved = asyncio.run(approve(db, row, f"Правка {index}"))
        repeated = asyncio.run(service.create_manual_candidate(db, kind="person", slug=str(index), reason=f"Правка {index}", changed_at=at.isoformat(), source_key=f"dec:{index}"))
        assert repeated["revision"] == approved["revision"]
    duplicate = asyncio.run(service.create_manual_candidate(db, kind="person", slug="0", reason="Ещё правка", changed_at=(now - timedelta(hours=1)).isoformat()))
    asyncio.run(approve(db, duplicate))
    public = asyncio.run(service.public_updates(db))
    assert len(public) == 4 and len({row["path"] for row in public}) == 4
    assert public[0]["at"] == now.isoformat()
    assert all(set(row) == {"kind", "title", "path", "at", "reason"} for row in public)
    db.people.rows[0]["status"] = "draft"
    assert "/people/0" not in {row["path"] for row in asyncio.run(service.public_updates(db))}


def test_objectid_uuid_parents_and_manual_source_key_collision():
    object_id = ObjectId("69689b6886d41cb5cb0aa853")
    parent = page("parent", id="parent-uuid", full_path="kvn/vl-kvn")
    season = page(object_id, id="season-uuid", slug="vl-2009", full_path="kvn/vl-kvn/vl-2009", parent_id="parent-uuid")
    db = Database(kvn=Collection([parent, season]))
    row = asyncio.run(service.create_manual_candidate(db, kind="kvn", slug="kvn/vl-kvn/vl-2009", reason="Уточнены результаты", source_key="dec:season"))
    assert row["page_id"] == str(object_id)
    asyncio.run(approve(db, row))
    assert asyncio.run(service.public_updates(db))[0]["path"] == "/kvn/vl-kvn/vl-2009"
    db.kvn.rows[0]["status"] = "draft"
    assert asyncio.run(service.public_updates(db)) == []
    db.kvn.rows[0]["status"] = "published"
    with pytest.raises(HTTPException) as error:
        asyncio.run(service.create_manual_candidate(db, kind="kvn", page_id="parent-uuid", reason="Другая правка", source_key="dec:season"))
    assert error.value.status_code == 409


def test_result_and_game_date_have_precise_suggestions_without_unsupported_participants():
    before = page(season_data={"all_teams": ["a"], "stages": [{"name": "Финал", "games": [{"name": "Игра", "date": "2026-01-01", "results": [{"name": "Команда", "total": 10}]}]}]})
    after = deepcopy(before); after["season_data"]["stages"][0]["games"][0]["results"][0]["total"] = 11
    row = asyncio.run(service.record_change(Database(), "kvn", before, after))
    assert row["status"] == "pending" and "участник" not in row["reason"].lower()
    assert "10" in row["changes"][0]["before"] and "11" in row["changes"][0]["after"]
    dated = deepcopy(before); dated["season_data"]["stages"][0]["games"][0]["date"] = "2026-01-02"
    row = asyncio.run(service.record_change(Database(), "kvn", before, dated))
    assert "данные игры" in row["reason"] and "результат" not in row["reason"]


def test_record_failure_does_not_fail_content_save(monkeypatch):
    db = Database()
    monkeypatch.setattr(db[service.COLLECTION], "update_one", AsyncMock(side_effect=RuntimeError("journal unavailable")))
    assert asyncio.run(service.record_change(db, "person", None, page())) is None


def test_editorial_routes_require_editor_and_never_accept_an_actor_from_the_body(monkeypatch):
    from routes import homepage as routes
    from utils.auth import require_editor
    db = Database(people=Collection([page()]))
    app = FastAPI(); app.include_router(routes.router, prefix="/api")
    monkeypatch.setattr(routes, "get_db", AsyncMock(return_value=db))
    client = TestClient(app)
    for method, path in [("GET", "/api/homepage/updates"), ("GET", "/api/homepage/updates/options?kind=person&q=xx"), ("POST", "/api/homepage/updates/manual"), ("POST", "/api/homepage/updates/id/decision")]:
        assert client.request(method, path, json={}).status_code in (401, 403)
    app.dependency_overrides[require_editor] = lambda: {"_id": "real-editor"}
    at = datetime.now(timezone.utc).isoformat()
    response = client.post("/api/homepage/updates/manual", json={"kind": "person", "page_id": "p", "reason": "Уточнена биография", "changed_at": at, "actor": "forged"})
    assert response.status_code == 200
    row = response.json()
    response = client.post(f"/api/homepage/updates/{row['id']}/decision", json={"expected_revision": row["revision"], "decision": "approve", "actor": "forged"})
    assert response.status_code == 200 and response.headers["cache-control"] == "private, no-store"
    assert db[service.COLLECTION].rows[0]["decided_by"] == "real-editor"


def test_manual_roster_edit_is_pending_and_public_does_not_publish_it():
    db = Database(teams=Collection([page("team")]), memberships=Collection([]))
    before = asyncio.run(service.roster_before(db, "team"))
    db.memberships.rows.append({"team_id": "team", "person_name": "Новый участник", "roles": ["капитан"], "from_year": 2026, "status": "current"})
    row = asyncio.run(service.record_roster_change(db, "team", before))
    assert row["status"] == "pending" and row["reason"] == "Обновлён состав команды"
    assert "Новый участник" in row["changes"][0]["after"]
    assert asyncio.run(service.public_updates(db)) == []
    asyncio.run(approve(db, row, "Обновлён состав команды"))
    assert len(asyncio.run(service.public_updates(db))) == 1


def test_explicit_person_admin_save_generates_pending_without_changing_save_response(monkeypatch):
    from models.content import PersonUpdate
    from routes import content_people
    from services import crud
    original = page(primary_tag="Тест", bio={"birth_date": "2001-01-01"})
    db = Database(people=Collection([original]))
    monkeypatch.setattr(crud, "get_db", AsyncMock(return_value=db))
    monkeypatch.setattr(crud, "sync_primary_tag_to_tags", AsyncMock(return_value=[]))
    monkeypatch.setattr(content_people, "_link_person_everywhere", AsyncMock())
    response = asyncio.run(content_people.update_person("p", PersonUpdate(bio={"birth_date": "2002-01-01"}), request=Request({"type": "http"})))
    assert response == {"id": "p", "updated": True}
    assert db.people.rows[0]["bio"]["birth_date"].startswith("2002-01-01")
    assert db[service.COLLECTION].rows[0]["status"] == "pending"
    assert asyncio.run(service.public_updates(db)) == []


def test_technical_generic_update_does_not_opt_into_the_homepage_journal(monkeypatch):
    from models.content import PersonUpdate
    from services import crud
    db = Database(people=Collection([page(primary_tag="Тест")]))
    monkeypatch.setattr(crud, "get_db", AsyncMock(return_value=db))
    monkeypatch.setattr(crud, "sync_primary_tag_to_tags", AsyncMock(return_value=[]))
    asyncio.run(crud.update_content("people", "p", PersonUpdate(title="Служебное исправление"), "Не найдено"))
    assert db[service.COLLECTION].rows == []


def test_native_public_reason_is_escaped_and_contains_no_editorial_details():
    from services.public_home import _render_recent_updates
    html = _render_recent_updates([{"kind": "Человек", "title": "Название", "path": "/people/person", "at": "2026-12-01T10:00:00Z", "reason": '<script>bad()</script>Уточнён год', "changes": [{"before": "PRIVATE"}], "decided_by": "PRIVATE"}])
    assert "Уточнён год" in html and "<script>" not in html and "PRIVATE" not in html


def test_a_new_roster_change_after_hiding_and_reverting_is_a_new_pending_event():
    db = Database(teams=Collection([page("team")]), memberships=Collection([]))
    member = {"team_id": "team", "person_name": "Участник", "roles": ["капитан"], "status": "current"}
    db.memberships.rows = [member]
    first = asyncio.run(service.record_roster_change(db, "team", []))
    hidden = asyncio.run(service.decide(db, first["_id"], expected_revision=first["revision"], decision="hide"))
    before = asyncio.run(service.roster_before(db, "team"))
    db.memberships.rows = []
    asyncio.run(service.record_roster_change(db, "team", before))
    db.memberships.rows = [member]
    repeated = asyncio.run(service.record_roster_change(db, "team", []))
    assert repeated["_id"] != hidden["_id"] and repeated["status"] == "pending"
    assert len(db[service.COLLECTION].rows) == 3


@pytest.mark.parametrize("module_name,function_name", [("content_people", "create_person"), ("content_teams", "create_team"), ("content_shows", "create_show")])
def test_internal_import_style_creation_does_not_enter_the_homepage_queue(monkeypatch, module_name, function_name):
    import importlib
    routes = importlib.import_module("routes." + module_name)
    creator = AsyncMock(return_value={"id": "created", "slug": "created"})
    recorder = AsyncMock()
    monkeypatch.setattr(routes, function_name + "_record", creator)
    monkeypatch.setattr(routes, "get_db", AsyncMock(side_effect=AssertionError("Внутренний вызов не должен читать БД для журнала")))
    monkeypatch.setattr(service, "record_saved_page", recorder)
    result = asyncio.run(getattr(routes, function_name)(object()))
    assert result["id"] == "created"
    recorder.assert_not_called()


def test_internal_person_import_update_does_not_opt_into_the_journal(monkeypatch):
    from models.content import PersonUpdate
    from routes import content_people
    updater = AsyncMock(return_value={"id": "p", "updated": True})
    monkeypatch.setattr(content_people, "update_content", updater)
    monkeypatch.setattr(content_people, "_link_person_everywhere", AsyncMock())
    asyncio.run(content_people.update_person("p", PersonUpdate(title="Импортированный текст")))
    assert "homepage_source" not in updater.call_args.kwargs


def test_canonical_editor_http_context_is_forwarded_to_the_common_kvn_writer(monkeypatch):
    from models.competition import SeasonUpdate
    from routes import competitions, content_kvn
    document = page("page", id="page-uuid")
    season = {"_id": "season", "page_collection": "kvn", "page_id": "page", "updated_at": "version"}
    db = Database(kvn=Collection([document]))
    writer = AsyncMock()
    monkeypatch.setattr(competitions, "get_db", AsyncMock(return_value=db))
    monkeypatch.setattr(competitions, "_get_season", AsyncMock(return_value=season))
    monkeypatch.setattr(competitions, "_season_response", AsyncMock(return_value={"ok": True}))
    monkeypatch.setattr(competitions, "_invalidate_season_cache", lambda: None)
    monkeypatch.setattr(content_kvn, "update_kvn", writer)
    request = Request({"type": "http"})
    result = asyncio.run(competitions.update_season("season", SeasonUpdate(expected_updated_at="version", expected_page_updated_at="page-version", editor_data={"stages": []}), request=request))
    assert result == {"ok": True}
    assert writer.call_args.kwargs["request"] is request


def test_hiding_one_approved_event_reveals_the_previous_approved_event_for_that_page():
    db = Database(people=Collection([page()]))
    now = datetime.now(timezone.utc)
    first = asyncio.run(service.create_manual_candidate(db, kind="person", slug="p", reason="Первая правка", changed_at=(now - timedelta(days=2)).isoformat()))
    asyncio.run(approve(db, first, "Первая правка"))
    latest = asyncio.run(service.create_manual_candidate(db, kind="person", slug="p", reason="Вторая правка", changed_at=(now - timedelta(days=1)).isoformat()))
    approved = asyncio.run(approve(db, latest, "Вторая правка"))
    assert asyncio.run(service.public_updates(db))[0]["reason"] == "Вторая правка"
    asyncio.run(service.decide(db, latest["_id"], expected_revision=approved["revision"], decision="hide"))
    assert asyncio.run(service.public_updates(db))[0]["reason"] == "Первая правка"
