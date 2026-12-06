"""Пакетная правка двух протоколов не меняет прочие игры и исходный HTML."""
import copy
import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from scripts.repair_kvn_protocols import build_protocol_plan, main
from services.competitions import TeamLookup, build_participations, legacy_to_season


PACKAGE_PATH = Path(__file__).resolve().parents[1] / "data" / "kvn_protocols_2025_2026.json"


def fixture():
    package = json.loads(PACKAGE_PATH.read_text(encoding="utf-8"))
    final = package["seasons"][0]
    teams = [{"_id": r["team_id"], "slug": r["team_slug"], "title": r["team_name"]} for r in final["game"]["teams"]]
    page = {"_id": final["page_id"], "full_path": final["path"], "status": "published",
            "modules": [{"id": module_id, "visible": True, "data": {"content": "Оригинальный HTML"}}
                        for module_id in final["hide_module_ids"]],
            "season_data": {"year": 2025, "winners": [{"slug": "sdelano-na-sahaline", "name": "Сделано на Сахалине"}],
                            "custom": {"keep": True}, "stages": [
                                {"name": "1/8 финала", "games": [{"id": "unrelated-game", "teams": []}]},
                                {"name": "1/4 финала", "games": []}, {"name": "1/2 финала", "games": []},
                                {"name": "Стадия 4", "games": [], "custom_stage": [1, 2]}]}}
    table = [["М", "Команда", *final["game"]["contests"], "Итого"]]
    for result in final["game"]["teams"]:
        table.append([result["place"], result["team_name"], *[result["scores"][c] for c in final["game"]["contests"]], result["total"]])
    page["modules"][1]["data"]["content"] = "<table>" + "".join("<tr>" + "".join(f"<td>{value}</td>" for value in row) + "</tr>" for row in table) + "</table>"
    for guard, module in zip(final["archive_module_guards"], page["modules"]):
        value = {k: module.get(k) for k in ("title", "type", "data")}
        guard["sha256"] = hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    season = legacy_to_season(page, {"_id": "league", "slug": "premier-liga", "show": "kvn"}, TeamLookup(teams))
    return package, teams, season, page, build_participations(season)


def fixed(plan, collection):
    return next(s["fixed"] for s in plan["sources"] if s["collection"] == collection)


def test_final_fills_empty_stage_and_preserves_old_protocol_and_html():
    package, teams, season, page, rows = fixture()
    before = copy.deepcopy((season, page, rows))
    plan = build_protocol_plan(package, teams, [season], [page], rows)
    final = fixed(plan, "seasons")["stages"][3]
    assert final["name"] == "Финал" and final["code"] == "final"
    assert len(final["games"]) == 1
    game = final["games"][0]
    assert game["date"] == "2025-10-29"
    assert game["host"] == "Арсений Агапов" and len(game["jury"]) == 5
    assert [r["total"] for r in game["results"]] == [15.5, 14.8, 14.7, 13.9]
    assert [r["is_winner"] for r in game["results"]] == [True, False, False, False]
    assert fixed(plan, "seasons")["stages"][:3] == season["stages"][:3]
    for old, new in zip(page["modules"], fixed(plan, "kvn")["modules"]):
        assert old["data"] == new["data"] and new["visible"] is False
    assert (season, page, rows) == before


def test_missing_team_or_preexisting_different_final_blocks_overwrite():
    package, teams, season, page, rows = fixture()
    plan = build_protocol_plan(package, teams[:-1], [season], [page], rows)
    assert not plan["sources"]
    assert plan["report"]["unresolved"]
    season["stages"][3]["games"] = [{"id": "different", "results": []}]
    plan = build_protocol_plan(package, teams, [season], [page], rows)
    assert not plan["sources"]
    assert plan["report"]["unresolved"]


def qualification_fixture():
    package = json.loads(PACKAGE_PATH.read_text(encoding="utf-8"))
    spec = package["seasons"][1]
    source = json.loads((PACKAGE_PATH.parents[2] / "content" / "kvn-vl-2026.json").read_text(encoding="utf-8"))
    after_notes = "Сохранить вступление.\n\n" + source["editorial_notes"]
    before_notes = after_notes
    for replacement in reversed(spec["editorial_notes"]["replacements"]):
        before_notes = before_notes.replace(replacement["after"], replacement["before"])
    spec["editorial_notes"]["after_sha256"] = hashlib.sha256(after_notes.encode("utf-8")).hexdigest()
    teams = [{"_id": "id-" + slug, "slug": slug, "title": slug} for game in spec["games"] for slug in game["slugs"]]
    games = []
    for gi, game_spec in enumerate(spec["games"]):
        protocol = game_spec.get("protocol")
        source_game = source["stages"][2]["games"][gi]
        corrections = {row["slug"]: row for row in (game_spec.get("score_corrections") or {}).get("results", [])}
        games.append({"id": game_spec["id"], "date": game_spec["date"], "name": "Полуфинал",
                      "contests": source_game["contests"], "teams": [
            {"team_slug": slug, "team_name": slug, "place": source_game["results"][ri]["place"],
             "total": corrections[slug]["before"]["total"] if slug in corrections else source_game["results"][ri]["total"],
             "scores": {} if protocol else copy.deepcopy(corrections[slug]["before"]["scores"] if slug in corrections else source_game["results"][ri]["scores"]),
             "passed": slug == "leon-killer", "is_additional": slug == "leon-killer", "is_winner": False}
            for ri, slug in enumerate(game_spec["slugs"]) ]})
    page = {"_id": spec["page_id"], "full_path": spec["path"], "status": "published", "season_data": {
        "year": 2026, "winners": [], "stages": [{"name": "1/8 финала", "games": []},
        {"name": "1/4 финала", "games": []}, {"name": "Полуфиналы", "games": games, "additional_teams": ["Леон Киллер"]}],
        "editorial_notes": before_notes,
        "import_source": {"fingerprint": spec["import_source"]["before_fingerprint"], "as_of": "2026-10-01", "url": "keep"}}}
    season = legacy_to_season(page, {"_id": "league", "slug": "vl-kvn", "show": "kvn"}, TeamLookup(teams))
    return package, teams, season, page, build_participations(season)


def test_first_semifinal_corrects_only_two_warmup_scores_and_totals():
    package, teams, season, page, rows = second_semifinal_fixture()
    spec = package["seasons"][1]
    package["seasons"] = [spec]
    # The second semifinal and qualification flags already match the previous repair.
    previous = build_protocol_plan(package, teams, [season], [page], rows)
    assert not previous["report"]["unresolved"]
    canonical, raw = fixed(previous, "seasons"), fixed(previous, "kvn")
    first = canonical["stages"][2]["games"][0]["results"]
    assert [(r["scores"]["Разминка"], r["total"]) for r in first] == [(3.7, 22.5), (3.8, 22.7), (4.8, 23.1)]
    for old, new in zip(season["stages"][2]["games"][0]["results"], first):
        assert {k: v for k, v in new.items() if k not in ("scores", "total", "passed", "is_additional")} == {
            k: v for k, v in old.items() if k not in ("scores", "total", "passed", "is_additional")}
        assert {k: v for k, v in new["scores"].items() if k != "Разминка"} == {
            k: v for k, v in old["scores"].items() if k != "Разминка"}
    assert [r["total"] for r in raw["season_data"]["stages"][2]["games"][0]["teams"]] == [22.5, 22.7, 23.1]


def previously_repaired_fixture():
    package, teams, season, page, _ = qualification_fixture()
    spec = package["seasons"][1]
    package["seasons"] = [spec]
    notes = "Сохранить вступление.\n\n" + json.loads(
        (PACKAGE_PATH.parents[2] / "content" / "kvn-vl-2026.json").read_text(encoding="utf-8"))["editorial_notes"]
    for replacement in reversed(spec["editorial_notes"]["replacements"][3:]):
        notes = notes.replace(replacement["after"], replacement["before"])
    for stage, legacy in ((season["stages"][2], False), (page["season_data"]["stages"][2], True)):
        stage["additional_notes"] = spec["stage_updates"]["additional_notes"]
        for game_spec, game in zip(spec["games"], stage["games"]):
            for ri, result in enumerate(game["teams" if legacy else "results"]):
                slug = result["team_slug" if legacy else "slug"]
                result.update(passed=slug in game_spec["direct"] or slug in game_spec["additional"], is_additional=slug in game_spec["additional"])
                if game_spec.get("protocol"):
                    result["scores"] = copy.deepcopy(game_spec["protocol"]["results"][ri]["scores"])
    for document in (season["extra"], page["season_data"]):
        document["editorial_notes"] = notes
        document["import_source"]["fingerprint"] = spec["import_source"]["intermediate_fingerprints"][-1]
    return package, teams, season, page, build_participations(season)


def test_four_guarded_rows_change_two_source_documents_and_four_derived_games_only():
    package, teams, season, page, rows = previously_repaired_fixture()
    originals = copy.deepcopy((season, page, rows))
    plan = build_protocol_plan(package, teams, [season], [page], rows)
    assert not plan["report"]["unresolved"]
    assert plan["report"]["summary"] == {"source_documents": 2, "source_fields": 20, "derived_seasons": 1,
                                         "derived_upserts": 4, "derived_removals": 0, "unresolved": 0}
    canonical, raw = fixed(plan, "seasons"), fixed(plan, "kvn")
    for gi, expected in ((0, [(3.7, 22.5), (3.8, 22.7), (4.8, 23.1)]), (2, [(3.9, 21.9), (4.9, 24.8), (4.7, 22.6)])):
        for document, field in ((canonical["stages"][2], "results"), (raw["season_data"]["stages"][2], "teams")):
            assert [(r["scores"]["Разминка"], r["total"]) for r in document["games"][gi][field]] == expected
    assert canonical["stages"][:2] == season["stages"][:2]
    assert canonical["stages"][2]["games"][1] == season["stages"][2]["games"][1]
    assert raw["season_data"]["stages"][2]["games"][1] == page["season_data"]["stages"][2]["games"][1]
    for change in plan["derived"]:
        for row in change["upserts"]:
            old = next(r for r in rows if r["_id"] == row["_id"])
            assert row["kind"] == "game"
            assert {k: v for k, v in old.items() if k not in ("scores", "total")} == {
                k: v for k, v in row.items() if k not in ("scores", "total")}
    assert (season, page, rows) == originals


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("gi,ri", [(0, 0), (0, 1), (2, 1), (2, 2)])
@pytest.mark.parametrize("mode", ["score", "total", "other_contest", "place", "only_score_after", "only_total_after"])
def test_guarded_correction_rejects_unknown_or_mixed_row_states(legacy, gi, ri, mode):
    package, teams, season, page, rows = previously_repaired_fixture()
    row = page["season_data"]["stages"][2]["games"][gi]["teams"][ri] if legacy else season["stages"][2]["games"][gi]["results"][ri]
    correction = next(r for r in package["seasons"][0]["games"][gi]["score_corrections"]["results"]
                      if r["slug"] == row["team_slug" if legacy else "slug"])
    if mode == "score": row["scores"]["Разминка"] = 4.2
    elif mode == "total": row["total"] = 24
    elif mode == "other_contest": row["scores"]["Приветствие"] = 4.2
    elif mode == "place": row["place"] = 9
    elif mode == "only_score_after": row["scores"] = copy.deepcopy(correction["after"]["scores"])
    else: row["total"] = correction["after"]["total"]
    originals = copy.deepcopy((season, page, rows))
    plan = build_protocol_plan(package, teams, [season], [page], rows)
    assert plan["report"]["unresolved"] and not plan["sources"] and not plan["derived"]
    assert (season, page, rows) == originals


def test_guarded_correction_repeats_and_resumes_after_any_source_layer():
    package, teams, season, page, rows = previously_repaired_fixture()
    plan = build_protocol_plan(package, teams, [season], [page], rows)
    canonical, raw = fixed(plan, "seasons"), fixed(plan, "kvn")
    updated_rows = {r["_id"]: r for r in rows}
    updated_rows.update({r["_id"]: r for d in plan["derived"] for r in d["upserts"]})
    repeated = build_protocol_plan(package, teams, [canonical], [raw], list(updated_rows.values()))
    assert not repeated["report"]["unresolved"] and not repeated["sources"] and not repeated["derived"]
    for canonical_done in (False, True):
        partial = build_protocol_plan(package, teams, [canonical if canonical_done else season], [page if canonical_done else raw], rows)
        assert not partial["report"]["unresolved"]
        assert [s["collection"] for s in partial["sources"]] == ["kvn" if canonical_done else "seasons"]
        assert partial["report"]["summary"]["derived_upserts"] == 4


def test_all_known_historical_fingerprints_work_in_both_layers_but_unknown_is_blocked():
    package, _, _, _, _ = previously_repaired_fixture()
    metadata = package["seasons"][0]["import_source"]
    known = [metadata["before_fingerprint"], *metadata["intermediate_fingerprints"]]
    assert len(known) == 3
    for canonical_fp in known:
        for raw_fp in known:
            package, teams, season, page, rows = qualification_fixture()
            package["seasons"] = [package["seasons"][1]]
            season["extra"]["import_source"]["fingerprint"] = canonical_fp
            page["season_data"]["import_source"]["fingerprint"] = raw_fp
            plan = build_protocol_plan(package, teams, [season], [page], rows)
            assert not plan["report"]["unresolved"], (canonical_fp, raw_fp)
    for legacy in (False, True):
        package, teams, season, page, rows = previously_repaired_fixture()
        (page["season_data"] if legacy else season["extra"])["import_source"]["fingerprint"] = "unknown"
        plan = build_protocol_plan(package, teams, [season], [page], rows)
        assert plan["report"]["unresolved"] and not plan["sources"] and not plan["derived"]


def test_guarded_package_and_import_source_fingerprints_match_the_actual_content():
    from models.season_import import SeasonImport
    from services.season_import import package_fingerprint
    package = json.loads(PACKAGE_PATH.read_text(encoding="utf-8"))
    spec = package["seasons"][1]
    content = json.loads((PACKAGE_PATH.parents[2] / "content" / "kvn-vl-2026.json").read_text(encoding="utf-8"))
    assert spec["import_source"]["after_fingerprint"] == package_fingerprint(SeasonImport.model_validate(content))
    assert spec["editorial_notes"]["after_sha256"] == hashlib.sha256(content["editorial_notes"].encode()).hexdigest()
    for gi in (0, 2):
        game_spec = spec["games"][gi]
        for row in game_spec["score_corrections"]["results"]:
            ri = game_spec["slugs"].index(row["slug"])
            incoming = content["stages"][2]["games"][gi]["results"][ri]
            assert {k: incoming[k] for k in ("scores", "total")} == row["after"]
            assert incoming["place"] == row["place"]
            incoming.update(copy.deepcopy(row["before"]))
    for replacement in reversed(spec["editorial_notes"]["replacements"][3:]):
        content["editorial_notes"] = content["editorial_notes"].replace(replacement["after"], replacement["before"])
    assert package_fingerprint(SeasonImport.model_validate(content)) == spec["import_source"]["intermediate_fingerprints"][-1]


@pytest.mark.parametrize("mode", ["other_game", "other_team", "missing_row", "contest", "other_score", "sum", "nonfinite"])
def test_correction_manifest_cannot_widen_the_approved_scope(mode):
    package, teams, season, page, rows = previously_repaired_fixture()
    game = package["seasons"][0]["games"][0]
    correction = game["score_corrections"]
    if mode == "other_game":
        package["seasons"][0]["games"][1]["score_corrections"] = game.pop("score_corrections")
    elif mode == "other_team": correction["results"][0]["slug"] = "eto-oni"
    elif mode == "missing_row": correction["results"].pop()
    elif mode == "contest": correction["contests"] = ["Другой конкурс"]
    elif mode == "other_score":
        correction["results"][0]["after"]["scores"]["Приветствие"] -= 0.1
        correction["results"][0]["after"]["total"] -= 0.1
    elif mode == "sum": correction["results"][0]["after"]["total"] = 25
    else: correction["results"][0]["before"]["scores"]["Разминка"] = float("nan")
    plan = build_protocol_plan(package, teams, [season], [page], rows)
    assert plan["report"]["unresolved"] and not plan["sources"] and not plan["derived"]


def second_semifinal_protocol():
    contests = ["Приветствие", "Разминка", "Музыкальный номер", "10 шуток про", "Домашнее задание"]
    return {"contests": contests, "results": [
        {"slug": "negoden", "place": 1, "total": 24.2, "scores": dict(zip(contests, [5, 4.8, 4.8, 4.8, 4.8]))},
        {"slug": "karakuz", "place": 2, "total": 23.7, "scores": dict(zip(contests, [4.7, 4.5, 5, 5, 4.5]))},
        {"slug": "ne-bespokoit", "place": 3, "total": 21.6, "scores": dict(zip(contests, [4.8, 4.2, 3.8, 4.5, 4.3]))},
    ]}


def second_semifinal_fixture():
    package, teams, season, page, _ = qualification_fixture()
    protocol = second_semifinal_protocol()
    package["seasons"][1]["games"][1]["protocol"] = protocol
    for stage, legacy in ((season["stages"][2], False), (page["season_data"]["stages"][2], True)):
        game = stage["games"][1]
        game["contests"] = protocol["contests"][:]
        for row, approved in zip(game["teams" if legacy else "results"], protocol["results"]):
            row.update(place=approved["place"], total=approved["total"], scores={})
    return package, teams, season, page, build_participations(season)


def test_second_semifinal_fills_fifteen_scores_in_both_layers_and_derived_records():
    package, teams, season, page, rows = second_semifinal_fixture()
    original = copy.deepcopy((season, page, rows))
    plan = build_protocol_plan(package, teams, [season], [page], rows)
    canonical, raw = fixed(plan, "seasons"), fixed(plan, "kvn")
    for layer, field in ((canonical["stages"][2], "results"), (raw["season_data"]["stages"][2], "teams")):
        assert [list(row["scores"].values()) for row in layer["games"][1][field]] == [
            [5, 4.8, 4.8, 4.8, 4.8], [4.7, 4.5, 5, 5, 4.5], [4.8, 4.2, 3.8, 4.5, 4.3],
        ]
        assert [row["total"] for row in layer["games"][1][field]] == [24.2, 23.7, 21.6]
        assert [row["passed"] for row in layer["games"][1][field]] == [True, False, False]
    assert canonical["stages"][2]["games"][0]["results"][2]["scores"] == season["stages"][2]["games"][0]["results"][2]["scores"]
    changed = [row for change in plan["derived"] for row in change["upserts"]
               if row.get("game_id") == "7506d390-295f-520c-b030-c8098c0dc0f3"]
    assert len(changed) == 3 and all(len(row["scores"]) == 5 for row in changed)
    assert (season, page, rows) == original


def test_second_semifinal_foreign_score_total_or_contest_blocks_the_plan():
    for mode in ("score", "total", "contest", "sum"):
        package, teams, season, page, rows = second_semifinal_fixture()
        if mode == "score": season["stages"][2]["games"][1]["results"][0]["scores"] = {"Приветствие": 4}
        elif mode == "total": page["season_data"]["stages"][2]["games"][1]["teams"][0]["total"] = 25
        elif mode == "contest": season["stages"][2]["games"][1]["contests"] = ["Другой конкурс"]
        else: package["seasons"][1]["games"][1]["protocol"]["results"][0]["scores"]["Приветствие"] = 4
        plan = build_protocol_plan(package, teams, [season], [page], rows)
        assert not plan["sources"] and not plan["derived"], mode
        assert any(item["path"] == "kvn/vl-kvn/vl-2026" for item in plan["report"]["unresolved"]), mode


def test_second_semifinal_accepts_intermediate_fingerprint_repeats_and_resumes_canonical_only():
    package, teams, season, page, rows = second_semifinal_fixture()
    spec = package["seasons"][1]
    package["seasons"] = [spec]
    intermediate = spec["import_source"]["intermediate_fingerprints"][0]
    season["extra"]["import_source"]["fingerprint"] = intermediate
    page["season_data"]["import_source"]["fingerprint"] = intermediate
    first = build_protocol_plan(package, teams, [season], [page], rows)
    assert not first["report"]["unresolved"]
    canonical, raw = fixed(first, "seasons"), fixed(first, "kvn")
    final_rows = {row["_id"]: row for row in rows}
    for change in first["derived"]:
        final_rows.update({row["_id"]: row for row in change["upserts"]})
    repeated = build_protocol_plan(package, teams, [canonical], [raw], list(final_rows.values()))
    assert not repeated["report"]["unresolved"] and not repeated["sources"] and not repeated["derived"]
    partial = build_protocol_plan(package, teams, [canonical], [page], rows)
    assert not partial["report"]["unresolved"]
    assert [change["collection"] for change in partial["sources"]] == ["kvn"]
    previous = copy.deepcopy(package)
    previous["seasons"][0]["import_source"]["after_fingerprint"] = intermediate
    previous["seasons"][0]["games"][1].pop("protocol")
    blocked = build_protocol_plan(previous, teams, [canonical], [raw], list(final_rows.values()))
    assert blocked["report"]["unresolved"] and not blocked["sources"] and not blocked["derived"]


def test_three_semifinals_keep_nine_rows_places_scores_losers_and_win_flags():
    package, teams, season, page, rows = qualification_fixture()
    plan = build_protocol_plan(package, teams, [season], [page], rows)
    updated = fixed(plan, "seasons")
    results = [r for game in updated["stages"][2]["games"] for r in game["results"]]
    assert len(results) == 9
    assert {r["slug"] for r in results if r["passed"]} == {"eto-oni", "negoden", "oborovich", "leon-killer"}
    assert {r["slug"] for r in results if r["is_additional"]} == {"leon-killer"}
    assert not any(r["is_winner"] for r in results)
    for gi, (old_game, new_game) in enumerate(zip(season["stages"][2]["games"], updated["stages"][2]["games"])):
        assert old_game["date"] == new_game["date"]
        for ri, (old, new) in enumerate(zip(old_game["results"], new_game["results"])):
            corrections = {row["slug"]: row for row in package["seasons"][1]["games"][gi].get("score_corrections", {}).get("results", [])}
            correction = corrections.get(old["slug"])
            assert old["place"] == new["place"]
            assert new["total"] == (correction["after"]["total"] if correction else old["total"])
            expected_scores = package["seasons"][1]["games"][gi].get("protocol")
            assert new["scores"] == (expected_scores["results"][ri]["scores"] if expected_scores else correction["after"]["scores"] if correction else old["scores"])
    after = package["seasons"][1]["import_source"]["after_fingerprint"]
    assert updated["extra"]["import_source"] == {"fingerprint": after, "as_of": "2026-10-01", "url": "keep"}
    assert fixed(plan, "kvn")["season_data"]["import_source"]["fingerprint"] == after
    corrected = updated["extra"]["editorial_notes"]
    assert corrected == fixed(plan, "kvn")["season_data"]["editorial_notes"]
    assert hashlib.sha256(corrected.encode("utf-8")).hexdigest() == package["seasons"][1]["editorial_notes"]["after_sha256"]
    assert corrected.startswith("Сохранить вступление.")
    assert updated["winners"] == [] and len(updated["stages"]) == 3


def test_idempotent_replay_and_final_jury_roles_keep_existing_person_links():
    package, teams, season, page, rows = fixture()
    rows.append({"_id": "unrelated-role", "season_id": season["_id"], "kind": "role", "person_id": "keep"})
    plan = build_protocol_plan(package, teams, [season], [page], rows)
    final_rows = {r["_id"]: r for r in rows}
    for change in plan["derived"]:
        final_rows.update({r["_id"]: r for r in change["upserts"]})
        for old in change["remove"]:
            final_rows.pop(old["_id"])
    assert final_rows["unrelated-role"]["person_id"] == "keep"
    jury = [r for r in final_rows.values() if r.get("role") == "jury"]
    assert len(jury) == 5 and all(r["games_count"] == 1 for r in jury)
    second = build_protocol_plan(package, teams, [fixed(plan, "seasons")], [fixed(plan, "kvn")], list(final_rows.values()))
    assert not second["sources"] and not second["derived"]


def test_unknown_fingerprint_and_changed_archive_block_mutations():
    package, teams, season, page, rows = qualification_fixture()
    season["extra"]["import_source"]["fingerprint"] = "another-import"
    plan = build_protocol_plan(package, teams, [season], [page], rows)
    assert not plan["sources"] and plan["report"]["unresolved"]
    package, teams, season, page, rows = fixture()
    page["modules"][1]["data"]["content"] = page["modules"][1]["data"]["content"].replace("15.5", "16.5")
    plan = build_protocol_plan(package, teams, [season], [page], rows)
    assert not plan["sources"] and plan["report"]["unresolved"]


def test_unconfirmed_progress_or_foreign_raw_id_blocks_protocol_changes():
    for mode in ("unexpected_passed", "unexpected_additional", "unexpected_winner", "raw_id", "legacy_id", "unknown_notes"):
        package, teams, season, page, rows = qualification_fixture()
        result = page["season_data"]["stages"][2]["games"][0]["teams"][0]
        if mode == "unexpected_passed":
            result["passed"] = True
        elif mode == "unexpected_additional":
            result["is_additional"] = True
        elif mode == "unexpected_winner":
            result["is_winner"] = True
        elif mode == "raw_id":
            result["team_id"] = "foreign"
        elif mode == "legacy_id":
            season["stages"][2]["games"][0]["results"][0]["legacy_team_id"] = "foreign"
        else:
            page["season_data"]["editorial_notes"] += " Неизвестная свежая правка."
        originals = copy.deepcopy((season, page, rows))
        plan = build_protocol_plan(package, teams, [season], [page], rows)
        assert not plan["sources"] and plan["report"]["unresolved"], mode
        assert (season, page, rows) == originals


def test_ne_kipishuy_passed_true_blocks_canonical_and_raw_writes():
    for legacy in (False, True):
        package, teams, season, page, rows = qualification_fixture()
        result = (page["season_data"]["stages"][2]["games"][0]["teams"][0] if legacy else
                  season["stages"][2]["games"][0]["results"][0])
        result["passed"] = True
        plan = build_protocol_plan(package, teams, [season], [page], rows)
        assert not plan["sources"] and not plan["derived"]
        assert any("Неподтверждённый проход" in item["reason"] for item in plan["report"]["unresolved"])


def test_existing_derived_custom_review_survives_and_other_game_is_not_replaced():
    package, teams, season, page, rows = fixture()
    page["season_data"]["stages"][0]["games"][0]["teams"] = [{
        "team_slug": "sdelano-na-sahaline", "team_name": "Сделано на Сахалине", "place": 2, "total": 10,
        "scores": {"Конкурс": 10}, "passed": True}]
    season = legacy_to_season(page, {"_id": "league", "slug": "premier-liga", "show": "kvn"}, TeamLookup(teams))
    rows = build_participations(season)
    custom = {"manual": True, "text": "Сохранить проверку редактора"}
    for row in rows:
        row["custom_review"] = copy.deepcopy(custom)
    other_game = next(r for r in rows if r["kind"] == "game")
    plan = build_protocol_plan(package, teams, [season], [page], rows)
    upserts = [r for item in plan["derived"] for r in item["upserts"]]
    assert all(r["_id"] != other_game["_id"] for r in upserts)
    previous_ids = {r["_id"] for r in rows}
    changed_existing = [r for r in upserts if r["_id"] in previous_ids]
    assert changed_existing
    assert all(r["custom_review"] == custom for r in changed_existing)


def test_intro_and_champion_additions_are_never_hidden_as_old_duplicates():
    for module_index in (0, 2):
        package, teams, season, page, rows = fixture()
        page["modules"][module_index]["data"]["content"] += " Новое дополнение редактора."
        plan = build_protocol_plan(package, teams, [season], [page], rows)
        assert not plan["sources"] and plan["report"]["unresolved"]
        assert page["modules"][module_index]["visible"] is True


def test_raw_winner_identity_and_id_must_match_canonical_before_final_fill():
    for field in ("slug", "name", "city", "team_id"):
        package, teams, season, page, rows = fixture()
        page["season_data"]["winners"][0][field] = "Новое противоречивое значение"
        plan = build_protocol_plan(package, teams, [season], [page], rows)
        assert not plan["sources"] and plan["report"]["unresolved"]


def test_cache_invalidated_after_partial_apply(tmp_path):
    package_path = tmp_path / "package.json"
    package_path.write_text(PACKAGE_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    plan = {"report": {"unresolved": [], "summary": {}, "cache_flush_required": False}, "sources": [], "derived": [], "targets": []}
    cursor = SimpleNamespace(to_list=AsyncMock(return_value=[]))
    collection = SimpleNamespace(find=lambda query: cursor)
    db = SimpleNamespace(teams=collection, seasons=collection, kvn=collection, participations=collection)

    async def interrupted(*args):
        plan["report"]["cache_flush_required"] = True
        raise RuntimeError("Частичная запись")

    with patch("utils.database.get_db", AsyncMock(return_value=db)), patch("utils.database.close_db", AsyncMock()), \
         patch("services.memberships.load_person_lookup", AsyncMock(return_value=None)), \
         patch("scripts.repair_kvn_protocols.build_protocol_plan", return_value=plan), \
         patch("scripts.repair_kvn_protocols.apply_lineup_plan", AsyncMock(side_effect=interrupted)), \
         patch("services.cache.cache_service.invalidate_everywhere", AsyncMock()) as invalidate:
        with pytest.raises(RuntimeError, match="Частичная запись"):
            asyncio.run(main(SimpleNamespace(package=package_path, report=tmp_path / "report.json", apply=True, snapshot_dir=None)))
        invalidate.assert_awaited_once_with(db)
    assert json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["cache_flushed"] is True
