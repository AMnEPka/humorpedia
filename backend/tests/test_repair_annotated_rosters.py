import asyncio
import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from scripts.repair_annotated_rosters import apply_plan, build_plan, fingerprint, membership_fingerprint, resume_plan
from services.memberships import PersonLookup, plan_roster_import


def fixture():
    before = '<ul><li><a href="/people/ivan">Иван Иванов</a></li></ul><p>Пояснение</p>'
    after = '<ul><li>Пётр Петров – автор (2024)</li><li><a href="/people/ivan">Иван Иванов</a></li></ul><p class="roster-context">Пояснение</p>'
    team = {"_id": "team", "slug": "team", "status": "published", "modules": [
        {"id": "roster", "type": "text_block", "data": {"title": "Состав команды", "content": before}},
        {"id": "history", "type": "text_block", "data": {"title": "История", "content": "<p>История</p>"}},
    ]}
    members = [{"_id": "existing-id", "team_id": "team", "source_ref": "roster", "source": "roster_text",
                "person_name": "Иван Иванов", "name_key": "иван иванов", "person_id": "ivan",
                "person_slug": "ivan", "roles": [], "note": "", "matched_by": "manual", "link_review_status": "confirmed"}]
    people = [{"_id": "ivan", "slug": "ivan", "title": "Иван Иванов", "status": "published"}]
    spec = {"id": "team", "slug": "team", "show_id": None, "expected_count": 2,
            "before_memberships_hash": membership_fingerprint(members),
            "modules": [{"id": "roster", "before_hash": fingerprint(before), "after": after}],
            "allowed_removals": [], "manual_annotations": [], "person_targets": [{"slug": "ivan", "id": "ivan"}]}
    return {"version": 1, "documents": [spec]}, team, members, people


def test_plan_is_read_only_and_preserves_existing_ids_and_editor_decisions():
    config, team, members, people = fixture()
    originals = copy.deepcopy((team, members, people))
    plan = build_plan(config, [team], members, people)
    assert (team, members, people) == originals
    entry = plan["teams"][0]
    assert len(entry["insert"]) == 1
    assert entry["insert"][0]["person_name"] == "Пётр Петров"
    assert entry["insert"][0]["person_id"] is None
    assert entry["insert"][0]["roles"] == ["автор"]
    assert entry["after_memberships"][1]["_id"] == "existing-id"
    assert entry["after_memberships"][1]["matched_by"] == "manual"
    assert entry["after_team"]["modules"][1] == team["modules"][1]


def test_applied_plan_and_ordinary_reimport_remain_idempotent():
    config, team, members, people = fixture()
    first = build_plan(config, [team], members, people)["teams"][0]
    after_team, after_members = first["after_team"], first["after_memberships"]
    again = build_plan(config, [after_team], after_members, people)
    assert again["teams"] == []
    reimported, _ = plan_roster_import(after_team, after_members, PersonLookup(people))
    assert membership_fingerprint(reimported) == membership_fingerprint(after_members)
    assert build_plan(config, [after_team], reimported, people)["teams"] == []


def test_changed_source_or_person_identity_blocks_the_entire_plan():
    config, team, members, people = fixture()
    changed = copy.deepcopy(team)
    changed["modules"][0]["data"]["content"] += "Правка редактора"
    with pytest.raises(ValueError, match="измен"):
        build_plan(config, [changed], members, people)
    people[0]["slug"] = "another"
    with pytest.raises(ValueError, match="ссылк"):
        build_plan(config, [team], members, people)


def test_a_later_rejection_is_not_undone_by_repeating_repair():
    config, team, members, people = fixture()
    first = build_plan(config, [team], members, people)["teams"][0]
    edited = copy.deepcopy(first["after_memberships"])
    edited[1].update(person_id=None, person_link_disabled=True, link_review_status="rejected")
    with pytest.raises(ValueError, match="редакт"):
        build_plan(config, [first["after_team"]], edited, people)


def test_partial_insert_can_resume_from_snapshot_without_reinserting_or_losing_views():
    config, team, members, people = fixture()
    saved = build_plan(config, [team], members, people)
    inserted = saved["teams"][0]["insert"][0]
    current_team = {**team, "views_count": 987}
    resumed = resume_plan(config, saved, [current_team], members + [inserted], people)
    assert len(resumed["teams"]) == 1
    assert resumed["teams"][0]["insert"] == []
    assert resumed["teams"][0]["after_team"]["views_count"] == 987
    assert len(resumed["teams"][0]["update"]) == 1
    assert resumed["teams"][0]["after_memberships"] == saved["teams"][0]["after_memberships"]


def test_resume_rejects_a_third_editorial_state_and_retries_tags_before_receipt():
    config, team, members, people = fixture()
    saved = build_plan(config, [team], members, people)
    after = saved["teams"][0]
    unfinished = copy.deepcopy(after["after_team"])
    unfinished.pop("annotated_roster_repair")
    resumed = resume_plan(config, saved, [unfinished], after["after_memberships"], people)
    assert len(resumed["teams"]) == 1
    assert resumed["teams"][0]["insert"] == resumed["teams"][0]["update"] == []
    edited = copy.deepcopy(after["after_memberships"])
    edited[0]["note"] = "Ручная правка"
    with pytest.raises(ValueError, match="редакт"):
        resume_plan(config, saved, [unfinished], edited, people)


def test_resume_never_restores_a_person_deleted_after_the_finished_receipt():
    config, team, members, people = fixture()
    saved = build_plan(config, [team], members, people)
    after = saved["teams"][0]
    deleted_later = after["after_memberships"][1:]
    with pytest.raises(ValueError, match="редакт"):
        resume_plan(config, saved, [after["after_team"]], deleted_later, people)


def test_confirmed_person_targets_must_still_be_published():
    config, team, members, people = fixture()
    people[0]["status"] = "draft"
    with pytest.raises(ValueError, match="ссылк"):
        build_plan(config, [team], members, people)


def test_failed_tag_sync_keeps_a_resumable_snapshot_and_no_finished_receipt(monkeypatch, tmp_path):
    from bson import json_util
    from services.cache import cache_service
    from services import membership_tags
    from test_membership_tags import Collection

    config, team, members, people = fixture()
    saved = build_plan(config, [team], members, people)
    db = SimpleNamespace(name="test", teams=Collection([{**team, "views_count": 22}]), memberships=Collection(members),
                         people=Collection(people), tags=Collection())
    monkeypatch.setattr(cache_service, "invalidate_everywhere", AsyncMock())
    monkeypatch.setattr(membership_tags, "sync_membership_tags", AsyncMock(side_effect=RuntimeError("tag sync failed")))
    backup = tmp_path / "before.json"
    with pytest.raises(RuntimeError, match="tag sync failed"):
        asyncio.run(apply_plan(db, saved, backup, "test"))
    snapshot = json_util.loads(backup.read_text(encoding="utf-8"))
    assert snapshot["plan"]["config_hash"] == fingerprint(config)
    assert "annotated_roster_repair" not in db.teams.rows[0]
    assert db.teams.rows[0]["views_count"] == 22
    resumed = resume_plan(config, snapshot["plan"], db.teams.rows, db.memberships.rows, people)
    assert resumed["teams"][0]["insert"] == resumed["teams"][0]["update"] == []
    monkeypatch.setattr(membership_tags, "sync_membership_tags", AsyncMock())
    asyncio.run(apply_plan(db, resumed, tmp_path / "resume-before.json", "test"))
    assert db.teams.rows[0]["views_count"] == 22
    assert build_plan(config, db.teams.rows, db.memberships.rows, people)["teams"] == []


def test_existing_backup_is_never_overwritten_and_blocks_all_database_writes(monkeypatch, tmp_path):
    from services.cache import cache_service
    from services import membership_tags
    from test_membership_tags import Collection

    config, team, members, people = fixture()
    saved = build_plan(config, [team], members, people)
    db = SimpleNamespace(name="test", teams=Collection([team]), memberships=Collection(members), people=Collection(people), tags=Collection())
    monkeypatch.setattr(cache_service, "invalidate_everywhere", AsyncMock())
    monkeypatch.setattr(membership_tags, "sync_membership_tags", AsyncMock())
    backup = tmp_path / "exists.json"
    backup.write_text("protected", encoding="utf-8")
    with pytest.raises(FileExistsError):
        asyncio.run(apply_plan(db, saved, backup, "test"))
    assert backup.read_text(encoding="utf-8") == "protected"
    assert db.teams.rows == [team]
    assert db.memberships.rows == members
