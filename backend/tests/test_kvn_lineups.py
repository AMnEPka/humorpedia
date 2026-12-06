"""Редакционные составы меняют ссылки, сохраняя исторический протокол."""
import copy
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from scripts.repair_kvn_lineups import apply_lineup_plan, build_lineup_plan
from scripts import repair_kvn_lineup_profiles as profiles
from scripts.repair_astana_profiles import profile_changes
from services.competitions import build_participations, legacy_to_season, TeamLookup


def test_astana_removes_only_the_verified_generated_table():
    table = {"id": "old-games", "data": {"auto_generated": True}}
    story = {"id": "history", "data": {"text": "История команды"}}
    doc = {"slug": "sbornaya-astany", "modules": [table, story]}
    spec = {"edits": [], "obsolete_game_tables": [{"id": table["id"], "hash": profiles.fingerprint(table)}]}

    assert profile_changes(doc, spec) == {"modules": [story]}
    assert profile_changes({**doc, "modules": [story]}, spec) == {}
    for modules in ([table, table, story], [{**table, "data": {"auto_generated": False}}, story]):
        with pytest.raises(ValueError, match="архивная таблица игр"):
            profile_changes({**doc, "modules": modules}, spec)


CONFIG = json.loads((Path(__file__).resolve().parents[1] / "data" / "kvn_lineup_links.json").read_text(encoding="utf-8"))
TEAMS = [
    {"_id": "8f952830-d6e7-4bcc-ab79-0f68abedfa8f", "slug": "4-tatarina", "title": "Четыре татарина", "facts": {"Город": "Казань"}},
    {"_id": "0fad25da-e8da-4dfa-a1f6-3900b34e6642", "slug": "4-tatarina-2", "title": "Четыре татарина (2-й состав)", "facts": {"Город": "Казань"}},
    {"_id": "8fb36459-342f-405c-bdfc-66ced658cba2", "slug": "atomnaya-sbornaya", "title": "Атомная сборная", "facts": {"Город": "Сосновый Бор"}},
    {"_id": "0f5fb339-fa68-49ce-a62f-3b3b4a64c3c9", "slug": "ngu", "title": "НГУ («В джазе только девушки»)", "facts": {"Город": "Новосибирск"}},
    {"_id": "b84fddd8-26ac-4cbe-8208-30d9db122710", "slug": "ngu-2", "title": "НГУ (2-й состав)", "facts": {"Город": "Новосибирск"}},
    {"_id": "f038a64e-1b81-481b-b0fc-f359aa9265f0", "slug": "chetyre-tatarina-3", "title": "Четыре татарина - 3", "facts": {"Город": "Казань"}},
    {"_id": "5580c637-30ab-52f4-9441-d965bfd3d4af", "slug": "profkom-samarskogo-politeha", "title": "Профком Самарского политеха", "facts": {"Город": "Самара"}},
]


def fixture(name, slug, year, league="vl-kvn", city=""):
    page = {"_id": "page", "full_path": f"kvn/{league}/season-{year}", "team_ids": [],
            "season_data": {"year": year, "all_teams": [{"name": name, "slug": slug, "city": city}],
                            "winners": [{"name": name, "slug": slug}],
                            "stages": [{"name": "Финал", "games": [{"id": "game", "date": f"{year}-12-01",
                                "teams": [{"team_name": name, "team_slug": slug, "city": city,
                                           "place": 1, "total": 17.4, "scores": {"ДЗ": 4.8}, "is_winner": True}]}]}]}}
    season = legacy_to_season(page, {"_id": "tournament", "slug": league, "show": "kvn"}, TeamLookup(TEAMS))
    return page, season, build_participations(season)


def planned(name, slug, year, league="vl-kvn", city="", config=CONFIG):
    page, season, rows = fixture(name, slug, year, league, city)
    return build_lineup_plan(config, TEAMS, [season], [page], rows)


def source(plan, collection):
    return next(s["fixed"] for s in plan["sources"] if s["collection"] == collection)


def test_tatars_2005_move_to_second_lineup_without_protocol_changes():
    page, season, rows = fixture("Четыре татарина", "4-tatarina", 2005, city="Казань")
    before = copy.deepcopy((page, season, rows))
    plan = build_lineup_plan(CONFIG, TEAMS, [season], [page], rows)
    result = source(plan, "seasons")["stages"][0]["games"][0]["results"][0]
    assert result["team_id"] == TEAMS[1]["_id"]
    assert result["slug"] == "4-tatarina-2"
    assert result["name"] == "Четыре татарина"
    assert (result["place"], result["total"], result["scores"], result["is_winner"]) == (1, 17.4, {"ДЗ": 4.8}, True)
    legacy = source(plan, "kvn")["season_data"]["stages"][0]["games"][0]["teams"][0]
    assert legacy["team_slug"] == "4-tatarina-2"
    assert legacy["team_id"] == TEAMS[1]["_id"]
    assert (page, season, rows) == before


def test_first_lineup_stays_and_confirmed_2010_uses_third_lineup():
    assert not planned("Четыре татарина", "4-tatarina", 2001)["sources"]
    page, season, rows = fixture("Четыре татарина", "4-tatarina", 2010, "premier-liga")
    page["full_path"] = season["page_path"] = "kvn/premier-liga/pl-2010"
    plan = build_lineup_plan(CONFIG, TEAMS, [season], [page], rows)
    assert source(plan, "seasons")["stages"][0]["games"][0]["results"][0]["slug"] == "chetyre-tatarina-3"


def test_vo_vse_tyazhkie_2020_resolves_absent_source_slug_and_raw_id():
    plan = planned("Во все тяжкие (Сосновый бор, ЛО)", "vo-vse-tyazhkie", 2020, "1l-kvn", "Сосновый бор, ЛО")
    result = source(plan, "seasons")["stages"][0]["games"][0]["results"][0]
    assert result["team_id"] == TEAMS[2]["_id"]
    assert result["slug"] == "atomnaya-sbornaya"
    assert result["name"] == "Во все тяжкие (Сосновый бор, ЛО)"
    raw = source(plan, "kvn")["season_data"]["stages"][0]["games"][0]["teams"][0]
    assert (raw["team_id"], raw["team_slug"]) == (TEAMS[2]["_id"], "atomnaya-sbornaya")


def test_ngu_1993_winner_and_refs_use_early_id_without_renaming():
    plan = planned("НГУ", "ngu-2", 1993, city="Новосибирск")
    season = source(plan, "seasons")
    assert season["winners"][0]["team_id"] == TEAMS[3]["_id"]
    assert season["winners"][0]["name"] == "НГУ"
    assert season["teams"][0]["slug"] == "ngu"
    assert source(plan, "kvn")["season_data"]["winners"][0]["slug"] == "ngu"
    actual_raw = planned("НГУ", "НГУ", 1993)
    assert source(actual_raw, "seasons")["winners"][0]["team_id"] == TEAMS[3]["_id"]
    assert source(actual_raw, "kvn")["season_data"]["winners"][0]["slug"] == "ngu"


def test_ngu_1988_1991_display_labels_only_change_approved_years():
    for year in (1988, 1991):
        plan = planned("НГУ («В джазе только девушки»)", "ngu", year)
        assert source(plan, "seasons")["stages"][0]["games"][0]["results"][0]["name"] == "НГУ"
        plan = planned("НГУ (Новосибирск)", "ngu", year)
        assert source(plan, "kvn")["season_data"]["stages"][0]["games"][0]["teams"][0]["team_name"] == "НГУ (г. Новосибирск)"
    assert not planned("НГУ («В джазе только девушки»)", "ngu", 1993)["sources"]


def test_samara_requires_separate_approved_card_and_keeps_sbornaya_distinct():
    page, season, rows = fixture("Профком Самарского политеха", "ssp", 2026, "premier-liga", "Самара")
    page["full_path"] = season["page_path"] = "kvn/premier-liga/pl-2026"
    plan = build_lineup_plan(CONFIG, TEAMS, [season], [page], rows)
    assert source(plan, "seasons")["teams"][0]["slug"] == "profkom-samarskogo-politeha"
    assert not planned("Сборная Самарского Политеха", "ssp", 2024, "premier-liga")["sources"]


def test_unknown_target_wrong_city_and_third_lineup_are_not_guessed():
    missing = copy.deepcopy(CONFIG)
    next(r for r in missing["rules"] if r["key"] == "atomnaya")["target"]["id"] = "not-found"
    plan = planned("Во все тяжкие", "vo-vse-tyazhkie", 2020, config=missing)
    assert not plan["sources"]
    assert any(r["reason"] == "target_not_found" for r in plan["report"]["unresolved"])
    assert not planned("Четыре татарина", "4-tatarina", 2005, city="Москва")["sources"]
    assert not planned("Четыре татарина - 3", "chetyre-tatarina-3", 2009)["sources"]


def test_lineup_plan_is_idempotent_and_preserves_unrelated_derived():
    page, season, rows = fixture("Четыре татарина", "4-tatarina", 2005)
    role = {"_id": "role", "season_id": season["_id"], "kind": "role", "person_id": "person"}
    plan = build_lineup_plan(CONFIG, TEAMS, [season], [page], rows + [role])
    updated_rows = {r["_id"]: r for r in rows + [role]}
    for item in plan["derived"]:
        updated_rows.update({r["_id"]: r for r in item["upserts"]})
        for row in item["remove"]:
            updated_rows.pop(row["_id"])
    assert updated_rows["role"] == role
    second = build_lineup_plan(CONFIG, TEAMS, [source(plan, "seasons")], [source(plan, "kvn")], list(updated_rows.values()))
    assert not second["sources"] and not second["derived"]


def test_page_backlinks_move_only_obsolete_id_and_preserve_other_links():
    page, season, rows = fixture("Четыре татарина", "4-tatarina", 2005)
    page["team_ids"] = [TEAMS[0]["_id"], "unrelated-team"]
    plan = build_lineup_plan(CONFIG, TEAMS, [season], [page], rows)
    assert source(plan, "kvn")["team_ids"] == [TEAMS[1]["_id"], "unrelated-team"]
    # Одна страница может содержать и второго, и ранний состав как отдельного гостя.
    season["teams"].append({"team_id": TEAMS[0]["_id"], "slug": "4-tatarina", "name": "Ранний состав — гость"})
    plan = build_lineup_plan(CONFIG, TEAMS, [season], [page], rows)
    assert source(plan, "kvn")["team_ids"] == [TEAMS[0]["_id"], TEAMS[1]["_id"], "unrelated-team"]


def test_second_tatars_lineup_is_limited_to_approved_competitions():
    for year, league in [(2003, "vl-kvn"), (2006, "vl-kvn"), (2011, "premier-liga"), (2017, "1l-kvn")]:
        plan = planned("Четыре татарина", "4-tatarina", year, league)
        assert not plan["sources"]
        assert plan["report"]["unresolved"]


def test_third_lineup_approved_2009_and_2011_are_clean_noops():
    for year, league in [(2009, "premier-liga"), (2011, "1l-kvn")]:
        plan = planned("Четыре татарина - 3", "chetyre-tatarina-3", year, league, "Казань")
        assert not plan["sources"] and not plan["derived"]
        assert not plan["report"]["unresolved"]


def test_overlapping_approvals_leave_rows_unmodified():
    config = copy.deepcopy(CONFIG)
    duplicate = copy.deepcopy(next(rule for rule in config["rules"] if rule["key"] == "atomnaya"))
    duplicate["key"] = "overlap"
    config["rules"].append(duplicate)
    plan = planned("Во все тяжкие", "vo-vse-tyazhkie", 2020, config=config)
    assert not plan["sources"]
    assert {item["reason"] for item in plan["report"]["unresolved"]} == {"ambiguous_rules"}


class LineupFakeDb(SimpleNamespace):
    def __getitem__(self, collection):
        return getattr(self, collection)


def test_apply_cas_stops_if_game_name_slug_or_order_changed(tmp_path):
    for field in ("name", "slug", "order"):
        page, season, rows = fixture("Четыре татарина", "4-tatarina", 2005)
        plan = build_lineup_plan(CONFIG, TEAMS, [season], [page], rows)
        current = copy.deepcopy(season)
        if field == "order":
            current["stages"][0]["games"].reverse()
            current["stages"][0]["games"][0]["results"].insert(0, {"name": "Новая строка"})
        else:
            current["stages"][0]["games"][0]["results"][0][field] = "Свежая правка редактора"
        untouched = copy.deepcopy(current)

        async def match_source(query, update):
            matches = all((key not in current) if value == {"$exists": False} else current.get(key) == value
                          for key, value in query.items())
            return SimpleNamespace(matched_count=int(matches))

        db = LineupFakeDb(
            teams=SimpleNamespace(find_one=AsyncMock(side_effect=lambda query: {
                **next(t for t in TEAMS if t["_id"] == query["_id"]), "views": 1234,
                "facts": {**next(t for t in TEAMS if t["_id"] == query["_id"])["facts"], "Капитан": "Свежая правка"},
            })),
            seasons=SimpleNamespace(update_one=AsyncMock(side_effect=match_source)),
            kvn=SimpleNamespace(update_one=AsyncMock()),
        )
        with pytest.raises(RuntimeError, match="Источник изменился"):
            asyncio.run(apply_lineup_plan(db, plan, tmp_path / f"{field}.json"))
        assert current == untouched
        db.kvn.update_one.assert_not_awaited()
        assert json.loads((tmp_path / f"{field}.json").read_text(encoding="utf-8"))["status"] == "interrupted"


def tatars_oul_profile_fixture(history_state="previous", timeline_state="previous"):
    package = json.loads((Path(__file__).resolve().parents[1] / "data" / "kvn_lineup_profiles.json")
                         .read_text(encoding="utf-8"))
    spec = next(item for item in package["documents"] if item["slug"] == "4-tatarina")
    edits = copy.deepcopy([edit for edit in spec["edits"] if "previous_after_hash" in edit])
    assert len(edits) == 2
    team = {"_id": spec["id"], "slug": spec["slug"], "modules": []}
    for edit in edits:
        key = edit["path"][-1]
        state = history_state if key == "content" else timeline_state
        value = copy.deepcopy(edit["value"])
        if state == "before":
            # Два исходных поля из снимка до миграции 2 декабря.
            value = "<p>...</p>" if key == "content" else [
                {"year": year, "date": "", "title": title, "description": ""}
                for year, title in [("1995", "Полуфинал Первой лиги"), ("1998", "Финал Высшей лиги"),
                                    ("1999", "Большой КиВиН в Золотом"), ("2001", "Четвертьфинал Высшей лиги"),
                                    ("2003-2005", "Второй состав команды")]
            ]
        elif state == "previous":
            if key == "content":
                start = value.index("<p>Сведения об итоге ОУЛ-2000 расходятся.")
                stop = value.index("<p>Позднее часть игроков", start)
                value = (value[:start] + value[stop:]).replace(
                    "в 2000-м выступила в полуфинале Открытой украинской лиги.",
                    "в 2000-м стала финалистом Открытой Украинской лиги.")
            else:
                event = next(event for event in value if event["year"] == "2000")
                event.update(title="Финал Открытой Украинской лиги", description="")
        expected_hash = edit[{"before": "before_hash", "previous": "previous_after_hash", "current": "after_hash"}[state]]
        assert profiles.fingerprint(value) == expected_hash
        team["modules"].append({"id": edit["path"][1], "data": {key: value}})
    team["modules"].append({"id": "unrelated", "data": {"content": "Редакторский текст"}})
    return team, edits


@pytest.mark.parametrize("states", [("before", "before"), ("previous", "previous"),
                                   ("current", "current"), ("previous", "current")])
def test_tatars_oul_profile_replay_accepts_original_previous_and_partial_states(states):
    team, edits = tatars_oul_profile_fixture(*states)
    before = copy.deepcopy(team)
    changes = profiles.edit_document(team, edits)
    updated = {**team, **changes}
    assert team == before
    assert updated["modules"][-1] == before["modules"][-1]
    assert profiles.edit_document(updated, edits) == {}
    for edit in edits:
        module = next(module for module in updated["modules"] if module["id"] == edit["path"][1])
        assert profiles.fingerprint(module["data"][edit["path"][-1]]) == edit["after_hash"]


@pytest.mark.parametrize("mutation", ["content", "event", "identity", "path", "previous_hash", "duplicate_module"])
def test_tatars_oul_profile_replay_rejects_unapproved_content_and_hash_exceptions(mutation):
    team, edits = tatars_oul_profile_fixture()
    if mutation == "content":
        team["modules"][1]["data"]["content"] += "<p>Свежая правка редактора.</p>"
    elif mutation == "event":
        team["modules"][0]["data"]["events"][0]["title"] = "Свежая правка редактора"
    elif mutation == "identity":
        team["_id"] = "other-lineup"
    elif mutation == "path":
        edits[0]["path"][1] = "other-module"
    elif mutation == "duplicate_module":
        team["modules"].append(copy.deepcopy(team["modules"][0]))
    else:
        edits[0]["previous_after_hash"] = profiles.fingerprint("Посторонний текст")
    before = copy.deepcopy(team)
    with pytest.raises(ValueError):
        profiles.edit_document(team, edits)
    assert team == before
