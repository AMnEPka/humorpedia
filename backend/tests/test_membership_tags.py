"""Membership changes keep team tags in sync without claiming editorial tags."""
import asyncio
import copy
import json
import re
from types import SimpleNamespace
from unittest.mock import AsyncMock

from routes import memberships as routes
from services.tags import tag_service
from services.membership_tags import plan_membership_tags, sync_membership_tags, team_membership_tag_plan
from services.memberships import import_team_rosters, link_person, unlink_person


def _matches(row, query):
    for key, value in query.items():
        if key == "$or":
            if not any(_matches(row, option) for option in value):
                return False
        elif isinstance(value, dict):
            if "$regex" in value:
                candidates = row.get(key) if isinstance(row.get(key), list) else [row.get(key)]
                flags = re.I if "i" in value.get("$options", "") else 0
                if not any(isinstance(candidate, str) and re.search(value["$regex"], candidate, flags)
                           for candidate in candidates):
                    return False
            if "$in" in value and row.get(key) not in value["$in"]:
                return False
            if "$ne" in value and row.get(key) == value["$ne"]:
                return False
            if "$exists" in value and (key in row) != value["$exists"]:
                return False
        elif row.get(key) != value:
            return False
    return True


class Cursor:
    def __init__(self, rows):
        self.rows = copy.deepcopy(rows)

    async def to_list(self, *_args):
        return self.rows

    def sort(self, *_args):
        return self

    def __aiter__(self):
        self.iterator = iter(self.rows)
        return self

    async def __anext__(self):
        try:
            return next(self.iterator)
        except StopIteration:
            raise StopAsyncIteration


class Collection:
    def __init__(self, rows=()):
        self.rows = copy.deepcopy(list(rows))
        self.writes = 0

    def find(self, query, *_args):
        return Cursor([row for row in self.rows if _matches(row, query)])

    async def find_one(self, query, *_args):
        return copy.deepcopy(next((row for row in self.rows if _matches(row, query)), None))

    async def insert_one(self, row):
        self.rows.append(copy.deepcopy(row))

    async def insert_many(self, rows, **_kwargs):
        self.rows.extend(copy.deepcopy(rows))

    async def update_one(self, query, change):
        row = next((row for row in self.rows if _matches(row, query)), None)
        if row is not None:
            row.update(copy.deepcopy(change.get("$set", {})))
            for key in change.get("$unset", {}):
                row.pop(key, None)
            self.writes += 1
        return SimpleNamespace(matched_count=int(row is not None), modified_count=int(row is not None))

    async def delete_one(self, query):
        matches = [row for row in self.rows if _matches(row, query)]
        self.rows = [row for row in self.rows if not _matches(row, query)]
        return SimpleNamespace(deleted_count=len(matches))

    async def delete_many(self, query):
        return await self.delete_one(query)

    async def update_many(self, query, change):
        count = 0
        for row in list(self.rows):
            if _matches(row, query):
                await self.update_one({"_id": row["_id"]}, change)
                count += 1
        return SimpleNamespace(modified_count=count)


def _db(monkeypatch):
    db = SimpleNamespace(
        teams=Collection([
            {"_id": "kvn", "tags": ["КВН", "Ручной человек"]},
            {"_id": "show-team", "show_id": "show", "tags": ["Команда шоу"]},
        ]),
        people=Collection([
            {"_id": "person", "slug": "person", "full_name": "Иван Иванов", "primary_tag": "Иван Иванов"},
            {"_id": "manual", "slug": "manual", "full_name": "Ручной человек", "primary_tag": "Ручной человек"},
        ]),
        memberships=Collection(),
        tags=Collection([{"_id": tag, "name": tag} for tag in ("КВН", "Ручной человек", "Команда шоу")]),
    )
    monkeypatch.setattr(routes, "get_db", AsyncMock(return_value=db))

    async def register(tags, *, db=db):
        for tag in tags:
            if not any(row["name"].casefold() == tag.casefold() for row in db.tags.rows):
                db.tags.rows.append({"_id": tag.casefold(), "name": tag})

    monkeypatch.setattr(tag_service, "sync_tags", AsyncMock(side_effect=register))
    return db


def test_create_membership_adds_person_primary_tag_to_team(monkeypatch):
    db = _db(monkeypatch)
    asyncio.run(routes.create_membership(routes.MembershipIn(team_id="kvn", person_id="person")))
    assert db.teams.rows[0]["tags"] == ["КВН", "Ручной человек", "Иван Иванов"]
    assert db.teams.rows[0]["membership_tags"] == ["Иван Иванов"]


def test_transfer_and_delete_membership_remove_only_managed_tags(monkeypatch):
    db = _db(monkeypatch)

    async def scenario():
        row = await routes.create_membership(routes.MembershipIn(team_id="kvn", person_id="person"))
        await routes.update_membership(row["_id"], routes.MembershipIn(team_id="show-team", person_id="person"))
        assert db.teams.rows[0]["tags"] == ["КВН", "Ручной человек"]
        assert db.teams.rows[1]["tags"] == ["Команда шоу", "Иван Иванов"]
        await routes.delete_membership(row["_id"])
        assert db.teams.rows[1]["tags"] == ["Команда шоу"]

    asyncio.run(scenario())


def test_existing_manual_tag_survives_membership_deletion(monkeypatch):
    db = _db(monkeypatch)

    async def scenario():
        row = await routes.create_membership(routes.MembershipIn(team_id="kvn", person_id="manual"))
        assert db.teams.rows[0].get("membership_tags", []) == []
        await routes.delete_membership(row["_id"])
        assert db.teams.rows[0]["tags"] == ["КВН", "Ручной человек"]

    asyncio.run(scenario())


def test_manual_person_slug_is_stored_as_canonical_id(monkeypatch):
    db = _db(monkeypatch)
    db.people.rows[0]["slug"] = "legacy-slug"
    row = asyncio.run(routes.create_membership(routes.MembershipIn(team_id="kvn", person_id="legacy-slug")))
    assert row["person_id"] == "person"
    assert db.teams.rows[0]["tags"][-1] == "Иван Иванов"


def test_backfill_is_idempotent_and_does_not_claim_existing_manual_tags(monkeypatch):
    db = _db(monkeypatch)
    db.memberships.rows = [
        {"team_id": "kvn", "person_id": "person", "matched_by": "manual", "link_review_status": "confirmed"},
        {"team_id": "kvn", "person_id": "manual", "matched_by": "manual", "link_review_status": "confirmed"},
    ]
    first = plan_membership_tags(db.teams.rows, db.memberships.rows, db.people.rows)
    assert first["summary"]["tags_added"] == 1
    assert first["changes"][0]["membership_tags"] == ["Иван Иванов"]
    asyncio.run(sync_membership_tags(db, ["kvn"]))
    writes = db.teams.writes
    assert plan_membership_tags(db.teams.rows, db.memberships.rows, db.people.rows)["changes"] == []
    asyncio.run(sync_membership_tags(db, ["kvn"]))
    assert db.teams.writes == writes
    assert tag_service.sync_tags.await_count == 1


def test_candidates_rejected_conflicts_and_missing_people_do_not_get_tags(monkeypatch):
    db = _db(monkeypatch)
    rows = [
        {"team_id": "kvn", "person_id": "person", "matched_by": "name"},
        {"team_id": "kvn", "person_id": "person", "link_review_status": "candidate"},
        {"team_id": "kvn", "person_id": "person", "person_link_disabled": True},
        {"team_id": "kvn", "person_id": "person", "person_link_disabled": True,
         "matched_by": "manual", "link_review_status": "confirmed"},
        {"team_id": "kvn", "person_id": "person", "person_slug": "manual"},
        {"team_id": "kvn", "person_id": "missing", "matched_by": "manual", "link_review_status": "confirmed"},
    ]
    plan = team_membership_tag_plan(db.teams.rows[0], rows, db.people.rows)
    assert plan["added"] == []
    assert plan["skipped"] == {"invalid_name": 6}


def test_last_confirmed_membership_controls_automatic_tag(monkeypatch):
    db = _db(monkeypatch)

    async def scenario():
        a = await routes.create_membership(routes.MembershipIn(team_id="kvn", person_id="person"))
        b = await routes.create_membership(routes.MembershipIn(team_id="kvn", person_id="person", status="former"))
        await routes.delete_membership(a["_id"])
        assert db.teams.rows[0]["tags"][-1] == "Иван Иванов"
        await routes.review_membership_link(b["_id"], routes.MembershipLinkReviewIn(action="reject"), {"_id": "editor"})
        assert db.teams.rows[0]["tags"] == ["КВН", "Ручной человек"]
        await routes.review_membership_link(b["_id"], routes.MembershipLinkReviewIn(action="confirm"), {"_id": "editor"})
        assert db.teams.rows[0]["tags"][-1] == "Иван Иванов"

    asyncio.run(scenario())


def test_roster_import_and_person_unlink_sync_tags(monkeypatch):
    db = _db(monkeypatch)
    db.teams.rows[0]["modules"] = [{"id": "roster", "type": "text_block", "data": {
        "title": "Состав команды", "content": '<p><a href="/people/person">Иван Иванов</a></p>',
    }}]

    async def scenario():
        await import_team_rosters(db, db.teams.rows[0])
        assert db.teams.rows[0]["tags"][-1] == "Иван Иванов"
        await unlink_person(db, "person")
        assert db.teams.rows[0]["tags"] == ["КВН", "Ручной человек"]
        await link_person(db, db.people.rows[0])
        assert db.teams.rows[0]["tags"][-1] == "Иван Иванов"

    asyncio.run(scenario())


def test_show_sections_reimport_keeps_each_membership_and_editor_link_decisions(monkeypatch):
    db = _db(monkeypatch)
    team = db.teams.rows[1]
    team["modules"] = [{"id": section, "type": "text_block", "data": {
        "title": title, "content": '<ul><li><a href="/people/person">Иван Иванов</a> — ' + role + '</li></ul>',
    }} for section, title, role in (
        ("concerts", "Состав в шоу «Концерты»", "капитан"),
        ("teams", "Состав в шоу «Команды»", "автор"),
    )]

    async def scenario():
        await import_team_rosters(db, team)
        assert len(db.memberships.rows) == 2
        for row in db.memberships.rows:
            row.update({"matched_by": "manual", "link_review_status": "confirmed"})
        await import_team_rosters(db, team)
        assert all(row["matched_by"] == "manual" for row in db.memberships.rows)
        originals = {row["source_ref"]: row["_id"] for row in db.memberships.rows}
        await routes.review_membership_link(originals["concerts"], routes.MembershipLinkReviewIn(action="reject"), {"_id": "editor"})
        await routes.review_membership_link(originals["teams"], routes.MembershipLinkReviewIn(action="confirm"), {"_id": "editor"})
        for _ in range(2):
            await import_team_rosters(db, team)
            assert len(db.memberships.rows) == 2
            rows = {row["source_ref"]: row for row in db.memberships.rows}
            assert rows["concerts"]["person_id"] is None
            assert rows["concerts"]["person_link_disabled"] is True
            assert rows["teams"]["person_id"] == "person"
            assert rows["teams"]["matched_by"] == "manual"
            assert rows["teams"]["roles"] == ["автор"]
            assert {row["source_ref"]: row["_id"] for row in db.memberships.rows} == originals

    asyncio.run(scenario())


def test_regular_roster_blocks_still_merge_roles_and_respect_manual_names(monkeypatch):
    db = _db(monkeypatch)
    team = db.teams.rows[0]
    team["modules"] = [{"id": role, "type": "text_block", "data": {
        "title": "Состав команды", "content": f"<p>Иван Иванов — {role}</p><p>Ручной человек</p>",
    }} for role in ("капитан", "автор")]
    db.memberships.rows = [{"_id": "manual", "team_id": "kvn", "source": "manual", "name_key": "ручной человек"}]
    asyncio.run(import_team_rosters(db, team))
    assert len(db.memberships.rows) == 2
    assert db.memberships.rows[1]["roles"] == ["капитан", "автор"]


def test_career_groups_show_sections_without_mixing_roles_or_years(monkeypatch):
    db = _db(monkeypatch)
    db.shows = Collection()
    db.participations = Collection()
    db.tournaments = Collection()
    db.memberships.rows = [
        {"_id": "concerts", "team_id": "show-team", "person_id": "person", "roster_section": "concerts",
         "roles": ["капитан"], "from_year": 2023, "to_year": 2024},
        {"_id": "teams", "team_id": "show-team", "person_id": "person", "roster_section": "teams",
         "roles": ["автор"], "from_year": 2025, "to_year": None},
        {"_id": "unconfirmed", "team_id": "show-team", "person_id": None, "candidate_person_id": "person"},
    ]
    result = asyncio.run(routes.person_career("person"))
    assert len(result["teams"]) == 1
    assert [(row["roster_section"], row["roles"], row["from_year"], row["to_year"])
            for row in result["teams"][0]["membership_sections"]] == [
        ("concerts", ["капитан"], 2023, 2024), ("teams", ["автор"], 2025, None),
    ]


def test_manual_tag_casing_is_preserved_and_archived_people_are_skipped(monkeypatch):
    db = _db(monkeypatch)
    db.teams.rows[0]["tags"].append("ИВАН ИВАНОВ")
    db.people.rows[1]["status"] = "archived"
    rows = [{"team_id": "kvn", "person_id": person["_id"], "matched_by": "manual",
             "link_review_status": "confirmed"} for person in db.people.rows]
    plan = team_membership_tag_plan(db.teams.rows[0], rows, db.people.rows)
    assert plan["tags"] == ["КВН", "Ручной человек", "ИВАН ИВАНОВ"]
    assert plan["membership_tags"] == []
    assert plan["skipped"] == {"invalid_name": 1}


def test_manual_removal_of_derived_tag_is_repaired_while_membership_remains(monkeypatch):
    db = _db(monkeypatch)

    async def scenario():
        await routes.create_membership(routes.MembershipIn(team_id="kvn", person_id="person"))
        db.teams.rows[0]["tags"].remove("Иван Иванов")
        await sync_membership_tags(db, ["kvn"])
        assert db.teams.rows[0]["tags"][-1] == "Иван Иванов"
        assert db.teams.rows[0]["membership_tags"] == ["Иван Иванов"]

    asyncio.run(scenario())


def test_primary_tag_rename_retains_automatic_ownership(monkeypatch):
    from services.crud import update_tags_everywhere
    db = _db(monkeypatch)
    for name in ("shows", "articles", "news", "quizzes", "wiki", "kvn"):
        setattr(db, name, Collection())

    async def scenario():
        await routes.create_membership(routes.MembershipIn(team_id="kvn", person_id="person"))
        await update_tags_everywhere(db, "Иван Иванов", "Иван (новый тег)")
        assert db.teams.rows[0]["membership_tags"] == ["Иван (новый тег)"]
        db.people.rows[0]["primary_tag"] = "Иван (новый тег)"
        assert await sync_membership_tags(db, ["kvn"]) == []
        await unlink_person(db, "person")
        assert db.teams.rows[0]["tags"] == ["КВН", "Ручной человек"]

    asyncio.run(scenario())


def test_offline_backfill_writes_report_without_changing_snapshot(monkeypatch, tmp_path):
    from scripts.backfill_membership_tags import main
    db = _db(monkeypatch)
    snapshot = {name: getattr(db, name).rows for name in ("teams", "memberships", "people")}
    snapshot["memberships"].append({"team_id": "kvn", "person_id": "person", "matched_by": "manual",
                                    "link_review_status": "confirmed"})
    source = tmp_path / "snapshot.json"
    report = tmp_path / "report.json"
    source.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
    before = source.read_bytes()
    asyncio.run(main(SimpleNamespace(snapshot=source, report=report, apply=False, backup=None)))
    assert source.read_bytes() == before
    assert json.loads(report.read_text(encoding="utf-8"))["summary"]["tags_added"] == 1
