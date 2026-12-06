"""Подтверждённая Юрмала НГУ не превращается в награду и сохраняет старый replay."""
import copy
import asyncio
import json
from pathlib import Path

import pytest

from scripts import repair_kvn_lineup_profiles as profiles
from scripts import repair_ngu_1997_participation as repair


OLD_PARAGRAPH = (
    '<p>Архив карточки упоминает поездку команды в Юрмалу. В опубликованном '
    '<a href="https://kvn.ru/news/14227">списке участников фестиваля 1997 года</a> '
    'НГУ отсутствует. Участие требует подтверждения.</p>'
)
HISTORY_ID = "250d2f95-0d02-4ac7-af2c-fbb41d06a2bf"
TIMELINE_ID = "e011544a-c669-4b6d-b6be-2553e278bfb2"


def team_fixture():
    return {
        "_id": "b84fddd8-26ac-4cbe-8208-30d9db122710", "slug": "ngu-2",
        "status": "published", "team_type": "kvn", "title": "НГУ (2-й состав)",
        "facts": {"Капитан": "Владимир Дуда"}, "tags": ["НГУ (2-й состав)"],
        "modules": [
            {"id": HISTORY_ID, "type": "text_block", "data": {
                "content": '<p>Вводная.</p><h3>Голосящий КиВиН 1997 года</h3> '
                           + OLD_PARAGRAPH + ' <h3>Вторая попытка</h3><p>Продолжение.</p>'}},
            {"id": TIMELINE_ID, "type": "timeline", "data": {"events": [
                {"year": "1997", "date": "", "title": "Полуфинал Высшей лиги", "description": ""},
                {"year": "1998", "date": "", "title": "Четвертьфинал и утешительная игра Высшей лиги", "description": ""},
            ]}},
            {"id": "roster", "type": "text_block", "data": {"content": "Состав команды"}},
        ],
    }


def changes(team):
    planner = getattr(profiles, "ngu_1997_changes", None)
    assert callable(planner), "Нет безопасного исправления подтверждённого участия НГУ"
    return planner(team)


def test_adds_participation_without_awards_or_changes_to_other_content():
    team = team_fixture()
    before = copy.deepcopy(team)
    patch = changes(team)
    assert team == before
    assert set(patch) == {"modules"}
    history = patch["modules"][0]["data"]["content"]
    assert OLD_PARAGRAPH not in history
    assert "w4-fwoZ6QX8" in history and "1997" in history and "Юрмале" in history
    assert history.startswith('<p>Вводная.</p><h3>Голосящий КиВиН 1997 года</h3> ')
    assert history.endswith(' <h3>Вторая попытка</h3><p>Продолжение.</p>')
    events = patch["modules"][1]["data"]["events"]
    assert len(events) == 3
    assert [event["year"] for event in events] == ["1997", "1997", "1998"]
    assert events[1] == before["modules"][1]["data"]["events"][0]
    assert events[2] == before["modules"][1]["data"]["events"][1]
    assert events[0]["title"] == "Участие в фестивале «Голосящий КиВиН»"
    assert "2 августа" in events[0]["description"]
    assert patch["modules"][2] == before["modules"][2]
    assert "награ" not in events[0]["description"].lower()
    assert changes({**team, **patch}) == {}


@pytest.mark.parametrize("finished_index", [0, 1])
def test_partial_application_finishes_only_the_remaining_part(finished_index):
    team = team_fixture()
    completed = changes(team)
    team["modules"][finished_index] = completed["modules"][finished_index]
    assert changes(team) == completed


@pytest.mark.parametrize("mode", ["identity", "duplicate_module", "paragraph", "event", "lowercase_event"])
def test_rejects_another_team_or_editorial_conflicts(mode):
    team = team_fixture()
    if mode == "identity":
        team["_id"] = "first-lineup"
    elif mode == "duplicate_module":
        team["modules"].append(copy.deepcopy(team["modules"][0]))
    elif mode == "paragraph":
        team["modules"][0]["data"]["content"] = OLD_PARAGRAPH.replace("требует", "ожидает")
    else:
        team["modules"][1]["data"]["events"].append({
            "year": "1997", "title": "Юрмала" if mode == "event" else "юрмала", "description": "Другой текст",
        })
    with pytest.raises(ValueError):
        changes(team)


def test_preserves_other_editorial_timeline_events():
    team = team_fixture()
    other = {"year": "1996", "date": "", "title": "Редакторское событие", "description": "Сохранить"}
    team["modules"][1]["data"]["events"].insert(0, other)
    patch = changes(team)
    assert patch["modules"][1]["data"]["events"][0] == other


def test_refuses_to_guess_chronology_when_semifinal_anchor_has_changed():
    team = team_fixture()
    team["modules"][1]["data"]["events"][0]["title"] = "Итоги Высшей лиги"
    with pytest.raises(ValueError):
        changes(team)


def test_december_second_profile_replay_preserves_confirmation_but_still_checks_drift():
    package = json.loads((Path(__file__).resolve().parents[1] / "data" / "kvn_lineup_profiles.json")
                         .read_text(encoding="utf-8"))
    spec = next(item for item in package["documents"] if item["slug"] == "ngu-2")
    edits = [edit for edit in spec["edits"] if edit["path"][:2] in (
        ["modules", HISTORY_ID], ["modules", TIMELINE_ID])]
    team = team_fixture()
    for edit in edits:
        module = next(m for m in team["modules"] if m["id"] == edit["path"][1])
        module["data"][edit["path"][-1]] = copy.deepcopy(edit["value"])
    confirmed = {**team, **changes(team)}
    assert profiles.edit_document(confirmed, edits) == {}
    confirmed["modules"][0]["data"]["content"] += "<p>Позднейшая редакторская правка.</p>"
    with pytest.raises(ValueError, match="Редакционное поле изменилось"):
        profiles.edit_document(confirmed, edits)


def test_dry_run_writes_reviewable_guarded_plan_without_calling_writer(tmp_path, monkeypatch):
    class Teams:
        async def find_one(self, query):
            assert query == {"_id": "b84fddd8-26ac-4cbe-8208-30d9db122710", "slug": "ngu-2"}
            return team_fixture()

    class Database:
        name = "humorpedia_unified"
        teams = Teams()

    async def get_db():
        return Database()

    async def close_db():
        pass

    async def forbidden_writer(path):
        pytest.fail("dry-run вызвал запись в БД")

    monkeypatch.setattr(repair, "get_db", get_db)
    monkeypatch.setattr(repair, "close_db", close_db)
    monkeypatch.setattr(repair, "apply_plan", forbidden_writer)
    report = tmp_path / "plan.json"
    plan = asyncio.run(repair.run(report))
    assert json.loads(report.read_text(encoding="utf-8")) == plan
    assert len(plan) == 1
    assert plan[0]["before"] == {"modules": team_fixture()["modules"], "slug": "ngu-2", "status": "published"}
    assert set(plan[0]["after"]) == {"modules"}
    assert plan[0]["sources"][1]["url"].endswith("t=2328s")


def test_refuses_a_different_database_before_reading_team_or_writing_report(tmp_path, monkeypatch):
    class Database:
        name = "humorpedia"

    async def get_db():
        return Database()

    async def close_db():
        pass

    monkeypatch.setattr(repair, "get_db", get_db)
    monkeypatch.setattr(repair, "close_db", close_db)
    report = tmp_path / "plan.json"
    with pytest.raises(ValueError, match="Ожидалась база"):
        asyncio.run(repair.run(report, apply=True))
    assert not report.exists()
