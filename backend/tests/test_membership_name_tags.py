"""Name tags are independent of cards and never silently merge namesakes."""
import asyncio

from routes import memberships as routes
from services.membership_tags import plan_membership_tags, sync_membership_tags
from services.memberships import import_team_rosters
from test_membership_tags import Collection, _db


def test_unique_name_without_card_gets_tag_in_both_team_types(monkeypatch):
    db = _db(monkeypatch)
    db.people.rows = []
    db.memberships.rows = [
        {"_id": "a", "team_id": "kvn", "person_name": "Никита Новиков"},
        {"_id": "b", "team_id": "show-team", "person_name": "Алексей Петров", "status": "former"},
    ]
    report = plan_membership_tags(db.teams.rows, db.memberships.rows, [])
    assert report["summary"]["tags_added"] == 2
    asyncio.run(sync_membership_tags(db, ["kvn", "show-team"]))
    assert db.teams.rows[0]["membership_tags"] == ["Никита Новиков"]
    assert db.teams.rows[1]["membership_tags"] == ["Алексей Петров"]


def test_new_namesake_withdraws_earlier_automatic_tag_globally(monkeypatch):
    db = _db(monkeypatch)
    db.people.rows = []

    async def scenario():
        first = await routes.create_membership(routes.MembershipIn(team_id="kvn", person_name="Никита Новиков"))
        assert "Никита Новиков" in db.teams.rows[0]["tags"]
        second = await routes.create_membership(routes.MembershipIn(team_id="show-team", person_name="Новиков Никита"))
        assert "Никита Новиков" not in db.teams.rows[0]["tags"]
        report = plan_membership_tags(db.teams.rows, db.memberships.rows, [])
        assert {row["reason"] for row in report["review"]} == {"ambiguous_name"}
        await routes.delete_membership(second["_id"])
        assert "Никита Новиков" in db.teams.rows[0]["tags"]
        assert db.memberships.rows[0]["_id"] == first["_id"]

    asyncio.run(scenario())


def test_candidate_and_independently_occupied_tags_wait_for_editor(monkeypatch):
    db = _db(monkeypatch)
    db.memberships.rows = [
        {"_id": "candidate", "team_id": "kvn", "person_name": "Иван Иванов", "candidate_person_id": "person"},
        {"_id": "occupied", "team_id": "show-team", "person_name": "Никита Новиков"},
        {"_id": "mono", "team_id": "kvn", "person_name": "Состав команды"},
        {"_id": "invalid", "team_id": "kvn", "person_name": "В составе команды выступали"},
    ]
    report = plan_membership_tags(db.teams.rows, db.memberships.rows, db.people.rows,
                                  tags=[{"name": "Никита Новиков"}])
    assert report["summary"]["tags_added"] == 0
    assert {row["membership"]["_id"]: row["reason"] for row in report["review"]} == {
        "candidate": "person_candidate", "occupied": "tag_collision", "mono": "invalid_name", "invalid": "invalid_name",
    }


def test_explicit_membership_tags_can_share_or_split_without_a_card(monkeypatch):
    db = _db(monkeypatch)
    db.people.rows = []
    db.memberships.rows = [
        {"_id": "a", "team_id": "kvn", "person_name": "Иван Иванов", "tag_name": "Иван Иванов (КВН)"},
        {"_id": "b", "team_id": "show-team", "person_name": "Иван Иванов", "tag_name": "Иван Иванов (шоу)"},
    ]
    report = plan_membership_tags(db.teams.rows, db.memberships.rows, [])
    assert [row["added"] for row in report["changes"]] == [["Иван Иванов (КВН)"], ["Иван Иванов (шоу)"]]
    db.memberships.rows[1]["tag_name"] = "Иван Иванов (КВН)"
    report = plan_membership_tags(db.teams.rows, db.memberships.rows, [])
    assert all(row["added"] == ["Иван Иванов (КВН)"] for row in report["changes"])


def test_manual_tag_decision_survives_roster_reimport(monkeypatch):
    db = _db(monkeypatch)
    team = db.teams.rows[0]
    team["modules"] = [{"id": "roster", "type": "text_block", "data": {
        "title": "Состав команды", "content": "<p>Никита Новиков</p>",
    }}]

    async def scenario():
        await import_team_rosters(db, team)
        db.memberships.rows[0].update(tag_name="Никита Новиков (уточнение)", tag_disabled=False,
                                       tag_reviewed_by="editor", tag_reviewed_at="now")
        original_id = db.memberships.rows[0]["_id"]
        await import_team_rosters(db, team)
        assert db.memberships.rows[0]["tag_name"] == "Никита Новиков (уточнение)"
        assert db.memberships.rows[0]["_id"] == original_id

    asyncio.run(scenario())


def test_review_assignment_has_context_and_rejects_stale_token(monkeypatch):
    from fastapi import HTTPException
    import pytest
    db = _db(monkeypatch)
    db.shows = Collection()
    db.people.rows = []
    db.memberships.rows = [
        {"_id": "a", "team_id": "kvn", "person_name": "Иван Иванов"},
        {"_id": "b", "team_id": "show-team", "person_name": "Иван Иванов"},
    ]
    db.teams.rows[0]["name"] = "Первая команда"

    async def scenario():
        queue = await routes.membership_tags_review(status="pending", skip=0, limit=50)
        row = next(row for row in queue["items"] if row["membership"]["_id"] == "a")
        assert len(row["related"]) == 2
        assert row["related"][0]["team_name"] == "Первая команда"
        payload = routes.MembershipTagReviewIn(action="assign", tag="Иван Иванов (Первый)", review_token=row["review_token"])
        await routes.review_membership_tag("a", payload, {"_id": "editor"})
        assert db.memberships.rows[0]["tag_name"] == "Иван Иванов (Первый)"
        with pytest.raises(HTTPException) as error:
            await routes.review_membership_tag("a", payload, {"_id": "editor"})
        assert error.value.status_code == 409

    asyncio.run(scenario())


def test_online_save_does_not_backfill_unrelated_teams(monkeypatch):
    db = _db(monkeypatch)
    db.people.rows = []
    db.memberships.rows = [{"_id": "old", "team_id": "show-team", "person_name": "Алексей Петров"}]
    asyncio.run(routes.create_membership(routes.MembershipIn(team_id="kvn", person_name="Никита Новиков")))
    assert "Никита Новиков" in db.teams.rows[0]["tags"]
    assert db.teams.rows[1]["tags"] == ["Команда шоу"]
    assert "membership_tags" not in db.teams.rows[1]


def test_new_namesake_invalidates_other_membership_review_token(monkeypatch):
    import pytest
    from fastapi import HTTPException
    db = _db(monkeypatch)
    db.people.rows = []
    db.memberships.rows = [{"_id": "old", "team_id": "kvn", "person_name": "Никита Новиков"}]

    async def scenario():
        queue = await routes.membership_tags_review(status="all", skip=0, limit=50)
        token = queue["items"][0]["review_token"]
        await routes.create_membership(routes.MembershipIn(team_id="show-team", person_name="Никита Новиков"))
        with pytest.raises(HTTPException) as error:
            await routes.review_membership_tag("old", routes.MembershipTagReviewIn(
                action="assign", tag="Никита Новиков", review_token=token,
            ), {"_id": "editor"})
        assert error.value.status_code == 409

    asyncio.run(scenario())


def test_own_registry_tag_is_idempotent_and_recovers_after_namesake_deleted(monkeypatch):
    db = _db(monkeypatch)
    db.people.rows = []

    async def scenario():
        await routes.create_membership(routes.MembershipIn(team_id="kvn", person_name="Никита Новиков"))
        db.tags = Collection([{"name": "Никита Новиков"}])
        assert plan_membership_tags(db.teams.rows, db.memberships.rows, [], db.tags.rows)["changes"] == []
        row = await routes.create_membership(routes.MembershipIn(team_id="show-team", person_name="Никита Новиков"))
        assert "Никита Новиков" not in db.teams.rows[0]["tags"]
        await routes.delete_membership(row["_id"])
        assert "Никита Новиков" in db.teams.rows[0]["tags"]

    asyncio.run(scenario())


def test_old_put_client_keeps_explicit_tag_and_manual_edit_of_name(monkeypatch):
    db = _db(monkeypatch)
    db.people.rows = []

    async def scenario():
        row = await routes.create_membership(routes.MembershipIn(
            team_id="kvn", person_name="Никита Новиков", tag_name="Никита Новиков (первый)",
        ))
        await routes.update_membership(row["_id"], routes.MembershipIn(
            team_id="kvn", person_name="Никита Новый", note="ручная правка",
        ))
        assert db.memberships.rows[0]["tag_name"] == "Никита Новиков (первый)"
        assert "Никита Новиков (первый)" in db.teams.rows[0]["tags"]

    asyncio.run(scenario())


def test_disable_and_reset_are_independent_of_card_link_review(monkeypatch):
    db = _db(monkeypatch)
    db.people.rows = []

    async def decide(action):
        queue = await routes.membership_tags_review(status="all", skip=0, limit=50)
        await routes.review_membership_tag("old", routes.MembershipTagReviewIn(
            action=action, review_token=queue["items"][0]["review_token"],
        ), {"_id": "editor"})

    async def scenario():
        db.memberships.rows = [{"_id": "old", "team_id": "kvn", "person_name": "Никита Новиков"}]
        await sync_membership_tags(db, ["kvn"])
        await decide("disable")
        assert "Никита Новиков" not in db.teams.rows[0]["tags"]
        assert db.memberships.rows[0]["tag_disabled"] is True
        await decide("reset")
        assert "Никита Новиков" in db.teams.rows[0]["tags"]
        assert not db.memberships.rows[0].get("person_id")

    asyncio.run(scenario())


def test_confirmed_cards_keep_their_existing_qualified_primary_tags(monkeypatch):
    db = _db(monkeypatch)
    people = [
        {"_id": "one", "full_name": "Екатерина Иванова", "primary_tag": "Екатерина Иванова"},
        {"_id": "two", "full_name": "Екатерина Иванова", "primary_tag": "Екатерина Иванова (другая)"},
    ]
    rows = [{"_id": person["_id"], "team_id": team["_id"], "person_id": person["_id"],
             "person_name": person["full_name"], "matched_by": "manual", "link_review_status": "confirmed"}
            for person, team in zip(people, db.teams.rows)]
    report = plan_membership_tags(db.teams.rows, rows, people)
    assert [row["added"] for row in report["changes"]] == [["Екатерина Иванова"], ["Екатерина Иванова (другая)"]]
    assert report["summary"]["pending"] == 0


def test_existing_own_manual_tag_stays_editor_owned_without_spurious_review(monkeypatch):
    db = _db(monkeypatch)
    db.people.rows = []
    db.teams.rows[0]["tags"].append("Никита Новиков")
    db.memberships.rows = [{"_id": "one", "team_id": "kvn", "person_name": "Никита Новиков"}]
    report = plan_membership_tags(db.teams.rows, db.memberships.rows, [], tags=[{"name": "Никита Новиков"}])
    assert report["summary"]["pending"] == 0
    assert report["changes"] == []
    db.memberships.rows = []
    asyncio.run(sync_membership_tags(db, ["kvn"]))
    assert "Никита Новиков" in db.teams.rows[0]["tags"]


def test_global_primary_tag_rename_updates_explicit_membership_choice(monkeypatch):
    from services.crud import update_tags_everywhere
    db = _db(monkeypatch)
    for name in ("shows", "articles", "news", "quizzes", "wiki", "kvn"):
        setattr(db, name, Collection())

    async def scenario():
        row = await routes.create_membership(routes.MembershipIn(
            team_id="kvn", person_id="person", tag_name="Иван Иванов",
        ))
        await update_tags_everywhere(db, "Иван Иванов", "Иван Иванов (новый)")
        db.people.rows[0]["primary_tag"] = "Иван Иванов (новый)"
        assert db.memberships.rows[0]["tag_name"] == "Иван Иванов (новый)"
        assert await sync_membership_tags(db, ["kvn"]) == []
        await routes.delete_membership(row["_id"])
        assert "Иван Иванов (новый)" not in db.teams.rows[0]["tags"]

    asyncio.run(scenario())


def test_unique_stage_names_and_unicode_spelling_do_not_require_cards(monkeypatch):
    db = _db(monkeypatch)
    rows = [{"_id": str(index), "team_id": "kvn", "person_name": name}
            for index, name in enumerate(("Мигель", "Натан", "Тимати", "Тарзан", "ST", "Артëм Рындов"))]
    report = plan_membership_tags(db.teams.rows, rows, [])
    assert report["summary"]["tags_added"] == 6
    assert report["summary"]["pending"] == 0


def test_sync_keeps_partial_write_evidence_when_later_team_fails(monkeypatch):
    import pytest
    db = _db(monkeypatch)
    db.people.rows = []
    db.memberships.rows = [
        {"_id": "a", "team_id": "kvn", "person_name": "Никита Новиков"},
        {"_id": "b", "team_id": "show-team", "person_name": "Алексей Петров"},
    ]
    original_update = db.teams.update_one

    async def fail_second(query, change):
        if query.get("_id") == "show-team":
            raise RuntimeError("second team write failed")
        return await original_update(query, change)

    monkeypatch.setattr(db.teams, "update_one", fail_second)
    applied = []
    with pytest.raises(RuntimeError, match="second team"):
        asyncio.run(sync_membership_tags(db, applied=applied))
    assert [row["team_id"] for row in applied] == ["kvn"]
    assert "Никита Новиков" in db.teams.rows[0]["tags"]
    assert "Алексей Петров" not in db.teams.rows[1]["tags"]


def test_apply_backfill_is_batched_backed_up_and_writes_report_only_twice(monkeypatch, tmp_path):
    import json
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from scripts import backfill_membership_tags as backfill
    from services.cache import cache_service
    from utils import database

    db = _db(monkeypatch)
    db.name = backfill.DEFAULT_DATABASE
    db.people.rows = []
    db.memberships.rows = [
        {"_id": "a", "team_id": "kvn", "person_name": "Никита Новиков"},
        {"_id": "b", "team_id": "show-team", "person_name": "Алексей Петров"},
    ]
    reads, writes = [], []
    for name in ("teams", "memberships", "people"):
        original_find = getattr(db, name).find

        def counting_find(*args, collection_name=name, find=original_find):
            reads.append(collection_name)
            return find(*args)

        monkeypatch.setattr(getattr(db, name), "find", counting_find)
    original_write = backfill.write_json

    def recording_write(path, value, **kwargs):
        writes.append(path)
        return original_write(path, value, **kwargs)

    monkeypatch.setattr(database, "get_db", AsyncMock(return_value=db))
    monkeypatch.setattr(database, "close_db", AsyncMock())
    monkeypatch.setattr(cache_service, "invalidate_everywhere", AsyncMock())
    monkeypatch.setattr(backfill, "write_json", recording_write)
    backup, report = tmp_path / "backup.json", tmp_path / "report.json"
    asyncio.run(backfill.main(SimpleNamespace(snapshot=None, apply=True, backup=backup, report=report)))
    assert all(reads.count(name) == 3 for name in ("teams", "memberships", "people"))
    assert writes.count(report) == 2 and writes.count(backup) == 1
    assert "membership_tags" not in json.loads(backup.read_text(encoding="utf-8"))["teams"][0]
    result = json.loads(report.read_text(encoding="utf-8"))
    assert len(result["applied"]) == 2
    assert result["remaining"]["teams_changed"] == 0


def test_failed_registry_write_is_repaired_even_with_no_team_changes(monkeypatch):
    import pytest
    from unittest.mock import AsyncMock
    from services.tags import tag_service
    db = _db(monkeypatch)
    db.people.rows = []
    original_sync = tag_service.sync_tags

    async def scenario():
        monkeypatch.setattr(tag_service, "sync_tags", AsyncMock(side_effect=RuntimeError("registry offline")))
        with pytest.raises(RuntimeError, match="registry offline"):
            await routes.create_membership(routes.MembershipIn(team_id="kvn", person_name="Никита Новиков"))
        report = plan_membership_tags(db.teams.rows, db.memberships.rows, [], db.tags.rows)
        assert report["changes"] == []
        assert report["registry_missing"] == ["Никита Новиков"]
        monkeypatch.setattr(tag_service, "sync_tags", original_sync)
        repaired = []
        assert await sync_membership_tags(db, ["kvn"], registry_applied=repaired) == []
        assert repaired == ["Никита Новиков"]
        assert any(row["name"] == "Никита Новиков" for row in db.tags.rows)

    asyncio.run(scenario())


def test_apply_backfill_repairs_registry_only_with_backup(monkeypatch, tmp_path):
    import json
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from scripts import backfill_membership_tags as backfill
    from services.cache import cache_service
    from utils import database
    db = _db(monkeypatch)
    db.name = backfill.DEFAULT_DATABASE
    db.people.rows = []
    db.teams.rows[0].update(tags=["Никита Новиков"], membership_tags=["Никита Новиков"],
                            membership_tag_history=["Никита Новиков"])
    db.memberships.rows = [{"_id": "one", "team_id": "kvn", "person_name": "Никита Новиков"}]
    monkeypatch.setattr(database, "get_db", AsyncMock(return_value=db))
    monkeypatch.setattr(database, "close_db", AsyncMock())
    monkeypatch.setattr(cache_service, "invalidate_everywhere", AsyncMock())
    backup, report = tmp_path / "backup.json", tmp_path / "report.json"
    asyncio.run(backfill.main(SimpleNamespace(snapshot=None, apply=True, backup=backup, report=report)))
    result = json.loads(report.read_text(encoding="utf-8"))
    assert result["changes"] == [] and result["applied"] == []
    assert result["registry_applied"] == ["Никита Новиков"]
    assert result["remaining"]["registry_tags_missing"] == 0
    assert all(row["name"] != "Никита Новиков" for row in json.loads(backup.read_text(encoding="utf-8"))["tags"])


def test_deleting_whole_show_team_recomputes_remaining_namesake(monkeypatch):
    from unittest.mock import AsyncMock
    from routes import content_teams
    db = _db(monkeypatch)
    db.people.rows = []
    db.memberships.rows = [
        {"_id": "one", "team_id": "kvn", "person_name": "Никита Новиков"},
        {"_id": "two", "team_id": "show-team", "person_name": "Никита Новиков"},
    ]
    monkeypatch.setattr(content_teams, "get_db", AsyncMock(return_value=db))

    async def delete(_collection, team_id, _message):
        await db.teams.delete_one({"_id": team_id})
        return {"id": team_id, "deleted": True}

    monkeypatch.setattr(content_teams, "delete_content", delete)
    asyncio.run(content_teams.delete_team("show-team"))
    assert db.memberships.rows == [{"_id": "one", "team_id": "kvn", "person_name": "Никита Новиков"}]
    assert "Никита Новиков" in db.teams.rows[0]["tags"]


def test_filtered_bulk_roster_import_keeps_old_name_context(monkeypatch):
    from services.memberships import import_all_rosters
    from test_membership_tags import Cursor
    db = _db(monkeypatch)
    db.people.rows = []
    db.teams.rows[0]["modules"] = [{"id": "empty", "type": "text_block", "data": {
        "title": "Состав команды", "content": "<p></p>",
    }}]
    db.memberships.rows = [
        {"_id": "one", "team_id": "kvn", "person_name": "Никита Новиков", "source": "roster_text"},
        {"_id": "two", "team_id": "show-team", "person_name": "Никита Новиков", "source": "roster_text"},
    ]
    original_find = db.teams.find

    def find(query, *args):
        if "$and" in query:
            return Cursor([db.teams.rows[0]])
        return original_find(query, *args)

    monkeypatch.setattr(db.teams, "find", find)
    result = asyncio.run(import_all_rosters(db, {"_id": "kvn"}))
    assert result["teams"] == 1
    assert db.memberships.rows == [{"_id": "two", "team_id": "show-team", "person_name": "Никита Новиков", "source": "roster_text"}]
    assert "Никита Новиков" in db.teams.rows[1]["tags"]
