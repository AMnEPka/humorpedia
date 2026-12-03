"""Точечная редакционная партия: исходные guards, повтор и частичное применение."""
import asyncio
import copy
import json
from pathlib import Path

import pytest

from scripts import repair_kvn_archive_facts as repair
from services.competitions import TeamLookup, build_participations, legacy_to_season


TEAMS = [{"_id": "a", "slug": "alpha", "title": "Альфа", "facts": {"Город": "Москва"}},
         {"_id": "b", "slug": "beta", "title": "Бета", "facts": {"Город": "Казань"}}]


def fixture():
    result = {"team_slug": "alpha", "team_name": "Альфа", "city": "Москва", "total": 5,
              "place": 1, "scores": {"Приветствие": 5}, "passed": True, "is_winner": False,
              "is_additional": False}
    page = {"_id": "page", "full_path": "kvn/vl-kvn/vl-2000", "updated_at": "before", "modules": [{"keep": True}],
            "season_data": {"year": 2000, "all_teams": [{"slug": "alpha", "name": "Альфа"}, {"slug": "beta", "name": "Бета"}],
                            "stages": [{"name": "1/8 финала", "games": [
                                {"id": "game", "name": "Первая 1/8 финала", "date": "1900-01-01", "teams": [copy.deepcopy(result), copy.deepcopy(result)], "host": "Ведущий"},
                                {"id": "unrelated", "name": "Другая игра", "date": "2000-02-01", "teams": [copy.deepcopy(result)]},
                            ]}]}}
    season = legacy_to_season(page, {"_id": "tournament", "slug": "vl-kvn", "show": "kvn"}, TeamLookup(TEAMS))
    season["updated_at"] = "before"
    raw_results = copy.deepcopy(page["season_data"]["stages"][0]["games"][0]["teams"])
    results = copy.deepcopy(season["stages"][0]["games"][0]["results"])
    corrected, corrected_raw = copy.deepcopy(results), copy.deepcopy(raw_results)
    corrected[1].update(team_id="b", slug="beta", name="Бета", city="Казань")
    corrected_raw[1].update(team_slug="beta", team_name="Бета", city="Казань")
    package = {"version": 1, "seasons": [{"key": "approved", "path": page["full_path"], "season_id": season["_id"], "page_id": page["_id"], "games": [{
        "stage_index": 0, "stage_id": season["stages"][0]["id"], "stage_name": "1/8 финала", "game_index": 0,
        "game_id": "game", "raw_game_id": "game", "game_name": "Первая 1/8 финала", "sources": ["https://example.org/approved"],
        "updates": [{"field": "date", "before": {"canonical": "1900-01-01", "raw": "1900-01-01"}, "after": {"canonical": "2000-01-15", "raw": "2000-01-15"}},
                    {"field": "results", "row_index": 1, "before": {"canonical": results[1], "raw": raw_results[1]}, "after": {"canonical": corrected[1], "raw": corrected_raw[1]}}],
    }]}]}
    rows = build_participations(season)
    for row in rows:
        row["review_metadata"] = {"keep": True}
        if row["kind"] == "role":
            row.update(person_id="manual-person", matched_by="manual", participant_key="person:manual-person")
    return package, season, page, rows


def plan_for(package, season, page, rows, teams=TEAMS):
    return repair.build_repair_plan(package, teams, [season], [page], rows)


def final_documents(plan, season, page, rows):
    for source in plan["sources"]:
        if source["collection"] == "seasons": season = copy.deepcopy(source["fixed"])
        else: page = copy.deepcopy(source["fixed"])
    result = {row["_id"]: copy.deepcopy(row) for row in rows}
    for derived in plan["derived"]:
        for row in derived["upserts"]: result[row["_id"]] = copy.deepcopy(row)
        for row in derived["remove"]: result.pop(row["_id"], None)
    return season, page, list(result.values())


def test_confirmed_fields_only_preserve_scores_metadata_roles_and_inputs():
    package, season, page, rows = fixture()
    original = copy.deepcopy((package, season, page, rows))
    plan = plan_for(package, season, page, rows)
    assert not plan["report"]["unresolved"]
    fixed, raw, result = final_documents(plan, season, page, rows)
    game = fixed["stages"][0]["games"][0]
    assert game["date"] == "2000-01-15"
    assert [row["team_id"] for row in game["results"]] == ["a", "b"]
    assert [row["total"] for row in game["results"]] == [5, 5]
    assert raw["modules"] == page["modules"]
    assert raw["season_data"]["stages"][0]["games"][1] == page["season_data"]["stages"][0]["games"][1]
    assert all(row["review_metadata"] == {"keep": True} for row in result)
    assert [row for row in result if row["kind"] == "role"] == [row for row in rows if row["kind"] == "role"]
    assert (package, season, page, rows) == original


def test_full_replay_is_noop_and_source_only_partial_apply_resumes_derived():
    package, season, page, rows = fixture()
    plan = plan_for(package, season, page, rows)
    fixed, raw, after_rows = final_documents(plan, season, page, rows)
    repeated = plan_for(package, fixed, raw, after_rows)
    assert not repeated["sources"] and not repeated["derived"] and not repeated["report"]["unresolved"]
    resumed = plan_for(package, fixed, raw, rows)
    assert not resumed["sources"] and resumed["derived"] and not resumed["report"]["unresolved"]
    raw_only = plan_for(package, fixed, page, rows)
    assert [item["collection"] for item in raw_only["sources"]] == ["kvn"]


def test_partially_updated_derived_fields_are_accepted_but_foreign_values_block():
    package, season, page, rows = fixture()
    game_row = next(row for row in rows if row.get("game_id") == "game")
    game_row["date"] = "2000-01-15"
    assert not plan_for(package, season, page, rows)["report"]["unresolved"]
    game_row["total"] = 999
    plan = plan_for(package, season, page, rows)
    assert plan["report"]["unresolved"] and not plan["sources"] and not plan["derived"]


def test_date_only_batch_changes_no_participants_and_resumes_independently():
    package, season, page, rows = fixture()
    package["seasons"][0]["games"][0]["updates"].pop()
    plan = plan_for(package, season, page, rows)
    fixed, raw, after = final_documents(plan, season, page, rows)
    assert fixed["stages"][0]["games"][0]["results"] == season["stages"][0]["games"][0]["results"]
    assert raw["season_data"]["stages"][0]["games"][0]["teams"] == page["season_data"]["stages"][0]["games"][0]["teams"]
    for row in after:
        original = next(old for old in rows if old["_id"] == row["_id"])
        assert {k: v for k, v in row.items() if k != "date"} == {k: v for k, v in original.items() if k != "date"}


def test_roster_city_changes_only_unique_approved_rows_and_their_summary():
    package, season, page, rows = fixture()
    season["teams"][1]["city"] = page["season_data"]["all_teams"][1]["city"] = "Москва"
    rows = build_participations(season)
    package["seasons"][0]["roster_city"] = {"slug": "beta", "team_id": "b", "before": "Москва", "after": "Казань", "sources": ["https://example.org/approved"]}
    plan = plan_for(package, season, page, rows)
    assert not plan["report"]["unresolved"]
    fixed, raw, after = final_documents(plan, season, page, rows)
    assert fixed["teams"][1]["city"] == raw["season_data"]["all_teams"][1]["city"] == "Казань"
    assert next(row for row in after if row["kind"] == "season" and row["team_id"] == "b")["city"] == "Казань"
    assert not plan_for(package, fixed, raw, after)["derived"]
    season["teams"].append(copy.deepcopy(season["teams"][1]))
    assert plan_for(package, season, page, rows)["report"]["unresolved"]


@pytest.mark.parametrize("layer", ["canonical", "raw", "identity", "foreign_row"])
def test_source_or_identity_drift_blocks_the_entire_batch(layer):
    package, season, page, rows = fixture()
    if layer == "canonical": season["stages"][0]["games"][0]["date"] = "2000-01-16"
    elif layer == "raw": page["season_data"]["stages"][0]["games"][0]["teams"][1]["total"] = 999
    elif layer == "identity": season["stages"][0]["id"] = "changed"
    else: rows.append({"_id": "foreign", "kind": "game", "season_id": season["_id"], "game_id": "game"})
    plan = plan_for(package, season, page, rows)
    assert plan["report"]["unresolved"] and not plan["sources"] and not plan["derived"]


@pytest.mark.parametrize("mode", ["scores", "row_index", "target", "sources"])
def test_manifest_cannot_change_unapproved_values_or_reference_a_foreign_team(mode):
    package, season, page, rows = fixture()
    game = package["seasons"][0]["games"][0]
    if mode == "scores": game["updates"][1]["after"]["canonical"]["total"] = 6
    elif mode == "row_index": game["updates"][1]["row_index"] = 99
    elif mode == "target": game["updates"][1]["after"]["canonical"]["team_id"] = "not-beta"
    else: game["sources"] = []
    plan = plan_for(package, season, page, rows)
    assert plan["report"]["unresolved"] and not plan["sources"] and not plan["derived"]


def test_apply_creates_backup_before_writer_and_flushes_cache_even_after_interruption(tmp_path, monkeypatch):
    from services.cache import cache_service
    package, season, page, rows = fixture()
    plan = plan_for(package, season, page, rows)
    called = []

    async def writer(db, current, report_path):
        backup = current["report"].get("backup_path")
        assert backup and json.loads(Path(backup).read_text(encoding="utf-8"))["collections"]["kvn"][0] == page
        called.append("writer")
        current["report"]["cache_flush_required"] = True
        raise RuntimeError("partial write")

    async def flush(db): called.append("flush")
    monkeypatch.setattr(repair, "apply_lineup_plan", writer)
    monkeypatch.setattr(cache_service, "invalidate_everywhere", flush)
    with pytest.raises(RuntimeError, match="partial write"):
        asyncio.run(repair.apply_archive_plan(object(), plan, tmp_path / "report.json"))
    assert called == ["writer", "flush"]
    assert plan["report"]["cache_flushed"] is True


def test_cache_recovery_for_a_completed_batch_does_not_create_another_backup(tmp_path, monkeypatch):
    from services.cache import cache_service
    package, season, page, rows = fixture()
    first = plan_for(package, season, page, rows)
    fixed, raw, after = final_documents(first, season, page, rows)
    plan = plan_for(package, fixed, raw, after)
    assert not plan["sources"] and not plan["derived"]
    plan["report"]["cache_flush_required"] = True
    called = []

    async def writer(db, current, report_path): called.append("writer")
    async def flush(db): called.append("flush")
    monkeypatch.setattr(repair, "apply_lineup_plan", writer)
    monkeypatch.setattr(cache_service, "invalidate_everywhere", flush)
    asyncio.run(repair.apply_archive_plan(object(), plan, tmp_path / "report.json"))
    assert called == ["writer", "flush"]
    assert not list(tmp_path.glob("kvn-archive-facts-before-*.json"))
