"""Точные редакционные адреса не позволяют расширить ремонт на соседние записи."""
import asyncio
import copy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from scripts import repair_kvn_unresolved_20261206 as repair
from services.competitions import TeamLookup, build_participations, legacy_to_season, stable_id


PATH = "kvn/vl-kvn/vl-2012"
TEAMS = [{"_id": "target", "slug": "confirmed", "title": "Подтверждённая", "status": "published"}]


def fixture():
    page = {"_id": "page", "full_path": PATH, "team_ids": ["unrelated"], "modules": [{"custom": 1}],
            "season_data": {"year": 2012, "league_slug": "vl-kvn", "custom": {"keep": True},
                "all_teams": [{"name": "Историческая подпись", "slug": "", "custom": 2}],
                "stages": [{"name": "Финал", "games": [{"id": "final", "name": "Финал", "date": "2012-12-01",
                    "teams": [{"team_name": "Историческая подпись", "team_slug": "", "total": 17.5,
                               "scores": {"Приветствие": 5}, "place": 1, "is_winner": True,
                               "custom": {"keep": 3}}]}]}]}}
    season = legacy_to_season(page, {"_id": "league", "slug": "vl-kvn", "show": "kvn"}, TeamLookup(TEAMS))
    rows = build_participations(season)
    for row in rows:
        row["manual"] = {"keep": row["kind"]}
    rows.append({"_id": "person-role", "season_id": season["_id"], "kind": "role", "person_id": "person"})
    rule = {"season_path": PATH, "where": "results", "game_id": "final", "index": 0,
            "name": "Историческая подпись", "slug": "", "target_slug": "confirmed", "target_id": "target"}
    config = {"version": 1, "rules": [rule, {k: v for k, v in {**rule, "where": "teams"}.items() if k != "game_id"}]}
    return config, copy.deepcopy(TEAMS), [season], [page], rows


def fixed(plan, collection):
    return next(source["fixed"] for source in plan["sources"] if source["collection"] == collection)


def replay(state, plan, collections=("seasons", "kvn", "participations")):
    config, teams, seasons, pages, rows = copy.deepcopy(state)
    for source in plan["sources"]:
        if source["collection"] in collections:
            docs = seasons if source["collection"] == "seasons" else pages
            docs[docs.index(source["original"])] = source["fixed"]
    if "participations" in collections:
        by_id = {row["_id"]: row for row in rows}
        for item in plan["derived"]:
            by_id.update({row["_id"]: row for row in item["upserts"]})
            for row in item["remove"]:
                by_id.pop(row["_id"])
        rows = list(by_id.values())
    return config, teams, seasons, pages, rows


def test_links_both_versions_preserve_names_protocol_extras_and_search_links():
    state = fixture()
    before = copy.deepcopy(state)
    plan = repair.build_repair_plan(*state)
    assert plan["report"]["unresolved"] == []
    canonical = fixed(plan, "seasons")
    raw = fixed(plan, "kvn")
    result = canonical["stages"][0]["games"][0]["results"][0]
    assert (result["slug"], result["team_id"], result["legacy_team_id"]) == ("confirmed", "target", "target")
    assert (result["name"], result["total"], result["scores"], result["place"]) == ("Историческая подпись", 17.5, {"Приветствие": 5}, 1)
    assert result["extra"]["custom"] == {"keep": 3}
    assert canonical["teams"][0]["extra"]["team_id"] == "target"
    assert raw["season_data"]["all_teams"][0]["custom"] == 2
    assert raw["team_ids"] == ["unrelated", "target"]
    assert raw["modules"] == before[3][0]["modules"]
    after = replay(state, plan)
    summaries = [row for row in after[-1] if row["kind"] == "season"]
    assert len(summaries) == 1 and summaries[0]["participant_key"] == "team:target"
    assert summaries[0]["manual"] == {"keep": "season"}
    assert next(row for row in after[-1] if row["kind"] == "game")["manual"] == {"keep": "game"}
    assert after[-1][-1] == before[-1][-1] or before[-1][-1] in after[-1]
    assert state == before


def test_only_display_authorizes_renaming_and_manual_derived_protocol_is_preserved():
    state = fixture()
    state[0]["rules"][0]["display"] = "Новая подпись"
    game_row = next(row for row in state[-1] if row["kind"] == "game")
    game_row["total"] = 999
    plan = repair.build_repair_plan(*state)
    assert not plan["report"]["unresolved"]
    season, page = fixed(plan, "seasons"), fixed(plan, "kvn")
    assert season["stages"][0]["games"][0]["results"][0]["name"] == "Новая подпись"
    assert page["season_data"]["stages"][0]["games"][0]["teams"][0]["team_name"] == "Новая подпись"
    assert season["teams"][0]["name"] == "Историческая подпись"
    row = next(row for row in plan["derived"][0]["upserts"] if row["kind"] == "game")
    assert (row["total"], row["name"]) == (999, "Новая подпись")


@pytest.mark.parametrize("collections", [(), ("seasons",), ("kvn",), ("seasons", "kvn"), ("seasons", "kvn", "participations")])
def test_partial_sources_and_derived_replay_converge(collections):
    state = fixture()
    first = repair.build_repair_plan(*state)
    intermediate = replay(state, first, collections)
    resumed = repair.build_repair_plan(*intermediate)
    assert not resumed["report"]["unresolved"]
    final = replay(intermediate, resumed)
    clean = repair.build_repair_plan(*final)
    assert not clean["report"]["unresolved"]
    assert not clean["sources"] and not clean["derived"]
    assert len({row["_id"] for row in final[-1]}) == len(final[-1])


@pytest.mark.parametrize("container,field,value", [
    ("canonical", "name", "Соседняя запись"), ("canonical", "slug", "other"),
    ("canonical", "team_id", "foreign"), ("canonical", "legacy_team_id", "missing-id"),
    ("canonical", "person_id", "person"), ("canonical", "extra", {"team_id": "missing-id"}),
    ("raw", "team_name", "Соседняя запись"), ("raw", "team_slug", "other"),
    ("raw", "team_id", "missing-id"), ("raw", "person_id", "person"),
    ("raw", "extra", {"team_id": "missing-id"}),
])
def test_changed_or_foreign_reference_blocks_the_entire_plan(container, field, value):
    state = fixture()
    ref = state[2][0]["stages"][0]["games"][0]["results"][0] if container == "canonical" else state[3][0]["season_data"]["stages"][0]["games"][0]["teams"][0]
    ref[field] = value
    plan = repair.build_repair_plan(*state)
    assert plan["report"]["unresolved"]
    assert not plan["sources"] and not plan["derived"]
    assert PATH in plan["report"]["unresolved"][0]["reason"]


@pytest.mark.parametrize("mutation", ["path", "page_id", "show", "year", "league", "game_id", "game_name", "date", "scores", "count", "archived", "draft", "duplicate_slug"])
def test_mirrors_and_target_identity_must_match(mutation):
    state = fixture()
    _, teams, seasons, pages, _ = state
    season, page = seasons[0], pages[0]
    raw_game = page["season_data"]["stages"][0]["games"][0]
    if mutation == "path": page["full_path"] += "-other"
    elif mutation == "page_id": season["page_id"] = "other"
    elif mutation == "show": season["show"] = "other"
    elif mutation == "year": page["season_data"]["year"] = 2013
    elif mutation == "league": page["season_data"]["league_slug"] = "other"
    elif mutation == "game_id": raw_game["id"] = "other"
    elif mutation == "game_name": raw_game["name"] = "Другой финал"
    elif mutation == "date": raw_game["date"] = "2012-12-02"
    elif mutation == "scores": raw_game["teams"][0]["scores"] = {"Приветствие": 0}
    elif mutation == "count": raw_game["teams"].append(copy.deepcopy(raw_game["teams"][0]))
    elif mutation == "archived": teams[0]["status"] = "archived"
    elif mutation == "draft": teams[0]["status"] = "draft"
    elif mutation == "duplicate_slug": teams.append({**teams[0], "_id": "duplicate"})
    plan = repair.build_repair_plan(*state)
    assert plan["report"]["unresolved"]
    assert not plan["sources"] and not plan["derived"]


@pytest.mark.parametrize("field,value", [("season_path", "kvn/other/season"), ("game_id", "other"), ("person_id", "person")])
def test_existing_derived_identity_is_protected(field, value):
    state = fixture()
    next(row for row in state[-1] if row["kind"] == "game")[field] = value
    plan = repair.build_repair_plan(*state)
    assert plan["report"]["unresolved"]
    assert not plan["sources"] and not plan["derived"]


@pytest.mark.parametrize("kind", ["season", "game"])
def test_replay_checks_parent_url_even_when_every_link_is_already_correct(kind):
    state = fixture()
    completed = replay(state, repair.build_repair_plan(*state))
    next(row for row in completed[-1] if row["kind"] == kind)["season_path"] = "kvn/other/season"
    plan = repair.build_repair_plan(*completed)
    assert plan["report"]["unresolved"]
    assert "родительского сезона" in plan["report"]["unresolved"][0]["reason"]
    assert not plan["sources"] and not plan["derived"]


def test_extra_fields_of_placeholder_summaries_cannot_overwrite_each_other():
    state = fixture()
    season = state[2][0]
    state[-1].append({**next(row for row in state[-1] if row["kind"] == "season"),
                     "_id": stable_id(season["_id"], "season", "team:target"), "participant_key": "team:target",
                     "team_id": "target", "manual": {"conflict": True}})
    plan = repair.build_repair_plan(*state)
    assert plan["report"]["unresolved"]
    assert not plan["sources"] and not plan["derived"]


def test_apply_preflights_both_sources_even_when_one_mirror_is_already_correct(tmp_path):
    state = fixture()
    plan = repair.build_repair_plan(*state)
    state = replay(state, plan, ("kvn",))
    plan = repair.build_repair_plan(*state)
    db = SimpleNamespace(teams=SimpleNamespace(find_one=AsyncMock(return_value=state[1][0])))
    collections = {"seasons": SimpleNamespace(find_one=AsyncMock(return_value=state[2][0]), update_one=AsyncMock()),
                   "kvn": SimpleNamespace(find_one=AsyncMock(return_value=None), update_one=AsyncMock())}
    db = type("Database", (), {"__getitem__": lambda self, name: collections[name], "teams": db.teams})()
    with pytest.raises(RuntimeError, match="Источник изменился"):
        asyncio.run(repair.apply_repair_plan(db, plan, tmp_path / "report.json"))
    collections["seasons"].update_one.assert_not_awaited()
    assert json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["status"] == "interrupted"


def test_cli_snapshot_cannot_apply_or_connect_to_database(monkeypatch, tmp_path):
    args = SimpleNamespace(config=tmp_path / "config.json", report=tmp_path / "report.json", snapshot_dir=tmp_path, snapshot_suffix="before", apply=True, expected_db=None)
    args.config.write_text(json.dumps({"version": 1, "rules": []}), encoding="utf-8")
    from utils import database
    get_db = AsyncMock()
    monkeypatch.setattr(database, "get_db", get_db)
    with pytest.raises(ValueError, match="dry-run"):
        asyncio.run(repair.main(args))
    get_db.assert_not_awaited()


NEW_TEAM = {"id": "1497c5b8-5c21-5e6a-87ef-17e8108e9f81", "slug": "new-confirmed", "name": "Новая команда",
            "city": "Астана", "aliases": ["Историческое имя"], "description": "Подтверждённая команда КВН из Астаны."}


def new_team_fixture():
    state = fixture()
    state[0]["new_teams"] = [copy.deepcopy(NEW_TEAM)]
    for rule in state[0]["rules"]:
        rule.update(target_id=NEW_TEAM["id"], target_slug=NEW_TEAM["slug"])
    return state


def previous_team_fixture(keep_other=False):
    state = fixture()
    state[1].append({"_id": "previous", "slug": "previous", "name": "Прежняя команда", "status": "published"})
    season, page = state[2][0], state[3][0]
    refs = [(season["teams"][0], False), (season["stages"][0]["games"][0]["results"][0], False),
            (page["season_data"]["all_teams"][0], False), (page["season_data"]["stages"][0]["games"][0]["teams"][0], True)]
    for ref, raw_result in refs:
        ref.update(team_id="previous")
        ref["team_slug" if raw_result else "slug"] = "previous"
        if "legacy_team_id" in ref: ref["legacy_team_id"] = "previous"
    page["team_ids"].append("previous")
    for rule in state[0]["rules"]:
        rule.update(expected_team_id="previous", slug="previous")
    if keep_other:
        season["teams"].append({"name": "Прежняя команда", "slug": "previous", "team_id": "previous"})
        page["season_data"]["all_teams"].append({"name": "Прежняя команда", "slug": "previous", "team_id": "previous"})
    state[-1][:] = build_participations(season)
    return state


def test_new_team_is_in_dry_run_and_uses_the_normal_team_scaffold():
    state = new_team_fixture()
    plan = repair.build_repair_plan(*state)
    assert not plan["report"]["unresolved"]
    assert plan["creations"] == [NEW_TEAM]
    assert plan["report"]["summary"]["new_cards"] == 1
    assert fixed(plan, "seasons")["teams"][0]["team_id"] == NEW_TEAM["id"]
    doc = repair.make_team_model(NEW_TEAM).model_dump(by_alias=True)
    assert doc["_id"] == NEW_TEAM["id"] and doc["status"] == "published"
    assert doc["show_id"] is None and doc["team_type"] == "kvn"
    assert doc["facts"] == {"Город": "Астана", "Год основания": "—", "Капитан": "—"}
    assert doc["aliases"] == ["Историческое имя"]
    assert doc["seo"]["keywords"] == ["Новая команда", "Астана", "КВН"]
    intro = next(m for m in doc["modules"] if m["type"] == "text_block" and not m["data"].get("title"))
    assert intro["data"]["content"] == "<p>Подтверждённая команда КВН из Астаны.</p>"
    assert doc["logo"]["url"].startswith("/media/")
    assert not doc["member_ids"]


@pytest.mark.parametrize("collision", ["slug", "name_city", "id_name", "id_slug", "id_city", "archived"])
def test_incompatible_new_team_collision_blocks_all_sources(collision):
    state = new_team_fixture()
    doc = repair.make_team_model(NEW_TEAM).model_dump(by_alias=True)
    if collision in {"slug", "name_city"}: doc["_id"] = "other-owner"
    if collision == "name_city": doc["slug"] = "different-slug"
    if collision == "id_name": doc.update(name="Другая", title="Другая")
    if collision == "id_slug": doc["slug"] = "different-slug"
    if collision == "id_city": doc["facts"]["Город"] = "Другой город"
    if collision == "archived": doc["status"] = "archived"
    state[1].append(doc)
    plan = repair.build_repair_plan(*state)
    assert plan["report"]["unresolved"]
    assert not plan["creations"] and not plan["sources"] and not plan["derived"]


@pytest.mark.parametrize("keep_other", [False, True])
def test_explicit_previous_id_moves_only_selected_refs_and_preserves_other_page_links(keep_other):
    state = previous_team_fixture(keep_other)
    plan = repair.build_repair_plan(*state)
    assert not plan["report"]["unresolved"]
    assert fixed(plan, "kvn")["team_ids"] == ["unrelated"] + (["previous"] if keep_other else []) + ["target"]
    final = replay(state, plan)
    previous = [row for row in final[-1] if row.get("team_id") == "previous"]
    assert len(previous) == int(keep_other)
    if keep_other:
        assert previous[0]["kind"] == "season" and previous[0]["games_played"] == 0
    clean = repair.build_repair_plan(*final)
    assert not clean["report"]["unresolved"] and not clean["sources"] and not clean["derived"]


@pytest.mark.parametrize("change", ["missing_expected", "wrong_name", "wrong_slug", "missing_actual_id"])
def test_previous_id_requires_the_exact_explicit_rule(change):
    state = previous_team_fixture()
    if change == "missing_expected":
        for rule in state[0]["rules"]: rule.pop("expected_team_id")
    elif change == "wrong_name": state[0]["rules"][0]["name"] = "Другое имя"
    elif change == "wrong_slug": state[0]["rules"][0]["slug"] = "other"
    elif change == "missing_actual_id": state[2][0]["stages"][0]["games"][0]["results"][0]["team_id"] = None
    plan = repair.build_repair_plan(*state)
    assert plan["report"]["unresolved"]
    assert not plan["sources"] and not plan["derived"]


def test_interrupted_new_card_creation_and_sources_replay_safely(monkeypatch, tmp_path):
    from test_vul_team_catalog import Database
    config, teams, seasons, pages, rows = new_team_fixture()
    db = Database((teams, seasons, pages, rows))

    async def create(database, spec):
        await database.teams.insert_one(repair.make_team_model(spec).model_dump(by_alias=True))

    monkeypatch.setattr(repair, "_create_card", create)
    db.kvn.fail_write = 1
    plan = repair.build_repair_plan(config, *db.state())
    with pytest.raises(RuntimeError, match="Остановка теста"):
        asyncio.run(repair.apply_repair_plan(db, plan, tmp_path / "report.json"))
    resumed = repair.build_repair_plan(config, *db.state())
    assert not resumed["report"]["unresolved"] and not resumed["creations"]
    asyncio.run(repair.apply_repair_plan(db, resumed, tmp_path / "report.json"))
    clean = repair.build_repair_plan(config, *db.state())
    assert not clean["report"]["unresolved"] and not clean["sources"] and not clean["derived"]
    assert len([t for t in db.teams.rows if t["_id"] == NEW_TEAM["id"]]) == 1


def test_new_cards_require_the_real_unique_index_and_cannot_ignore_unresolved(monkeypatch, tmp_path):
    from test_vul_team_catalog import Database
    config, teams, seasons, pages, rows = new_team_fixture()
    db = Database((teams, seasons, pages, rows))
    db.teams.index_information = AsyncMock(return_value={})
    create = AsyncMock()
    monkeypatch.setattr(repair, "_create_card", create)
    plan = repair.build_repair_plan(config, *db.state())
    with pytest.raises(ValueError, match="индекса"):
        asyncio.run(repair.apply_repair_plan(db, plan, tmp_path / "report.json"))
    create.assert_not_awaited()
    config["rules"][0]["name"] = "Неверная подпись"
    blocked = repair.build_repair_plan(config, *db.state())
    with pytest.raises(ValueError, match="заблокировано"):
        asyncio.run(repair.apply_repair_plan(db, blocked, tmp_path / "blocked.json"))
