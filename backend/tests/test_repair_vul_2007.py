"""Один сезон, один симферопольский участник, три игры; без подмены тёзкой."""
import copy

from scripts.repair_vul_2007 import ARCHIVE_PARTICIPANTS, build_repair_plan
from services.competitions import TeamLookup, build_participations, legacy_to_season


TARGET = "8edba823-7938-4855-8a94-38114bde1cba"
SLUG = "eshchyo-simferopol"
TEAMS = [
    {"_id": TARGET, "slug": SLUG, "title": "Ещё Симферополь", "facts": {"Город": "Симферополь"}},
    {"_id": "petersburg", "slug": "eshchyo", "title": "Ещё", "facts": {"Город": "Санкт-Петербург"}},
    {"_id": "other", "slug": "other", "title": "Другая команда"},
    {"_id": "35d50488-ab0a-4b90-b796-5c4b25e607bb", "slug": "sbornaya-blagoveshhenska", "title": "Сборная Благовещенска", "facts": {"Город": "Благовещенск", "Год основания": "2020"}},
    *[{"_id": f"other-{i}", "slug": f"other-{i}", "title": f"Команда {i}"} for i in range(23)],
]


def fixture():
    old_results = [
        {"team_slug": SLUG, "team_name": "Ещё Симферополь", "city": "Симферополь", "total": 8, "place": 4,
         "scores": {}, "passed": True, "is_additional": True, "is_winner": False},
        {"team_slug": "", "team_name": "Ещё, Симферополь 12,8", "city": "", "total": 12.8, "place": 3,
         "scores": {}, "passed": True, "is_additional": True, "is_winner": False},
        {"team_slug": "", "team_name": "«Еще», г. Симферополь — 18,00", "city": "", "total": 18, "place": 2,
         "scores": {}, "passed": False, "is_additional": False, "is_winner": False},
    ]
    other = {"team_slug": "other", "team_name": "Другая команда", "place": 1, "total": 20, "scores": {"К": 20}}
    stages = []
    for si, (game_index, result_index, stage_name, game_name) in enumerate([
        (0, 3, "1/8 финала", "Первая 1/8 финала"),
        (1, 2, "1/4 финала", "Вторая 1/4 финала"),
        (0, 2, "1/2 финала", "Первая 1/2 финала"),
    ]):
        games = [{"name": "Другая игра", "teams": [copy.deepcopy(other)]} for _ in range(game_index)]
        games.append({"name": game_name, "teams": [copy.deepcopy(other) for _ in range(result_index)] + [old_results[si]], "date": "", "custom_game": si})
        stages.append({"name": stage_name, "games": games, "custom_stage": si})
    page = {"_id": "18205d28-2efb-48ad-a4af-5d930d9fc555", "full_path": "kvn/vul/vul-2007", "status": "published",
            "modules": [{"id": "167c43ab-4924-4b27-9ce1-1ffb3692efda", "data": {"content": "<ul>" + "".join(f"<li>{name}</li>" for name in ARCHIVE_PARTICIPANTS) + "</ul>"}}], "season_data": {
                "year": 2007, "all_teams": [{"slug": "other", "name": "Другая команда"},
                    {"slug": SLUG, "name": "Ещё Симферополь", "city": "Симферополь", "custom_ref": True}],
                "winners": [{"slug": "other", "name": "Другая команда"}], "stages": stages, "custom": [1, 2]}}
    extra = [{"slug": f"other-{i}", "name": f"Команда {i}"} for i in range(23)]
    page["season_data"]["all_teams"].extend(extra)
    page["season_data"]["all_teams"].append({"slug": "sbornaya-blagoveshhenska", "name": "Сборная Благовещенска", "city": "Благовещенск"})
    page["season_data"]["stages"][0]["games"].append({"name": "Другие участники", "teams": [
        {"team_slug": ref["slug"], "team_name": ref["name"], "place": 0, "total": 0} for ref in extra]})
    season = legacy_to_season(page, {"_id": "vul", "slug": "vul", "show": "kvn"}, TeamLookup(TEAMS))
    return season, page, build_participations(season)


def fixed(plan, collection):
    return next(s["fixed"] for s in plan["sources"] if s["collection"] == collection)


def test_three_results_share_simferopol_id_and_keep_scores_places_and_flags():
    season, page, rows = fixture()
    original = copy.deepcopy((season, page, rows))
    plan = build_repair_plan(TEAMS, [season], [page], rows)
    updated = fixed(plan, "seasons")
    assert updated["teams"][1]["name"] == "Ещё"
    results = [updated["stages"][si]["games"][gi]["results"][ri] for si, gi, ri in ((0, 0, 3), (1, 1, 2), (2, 0, 2))]
    assert all((r["name"], r["city"], r["slug"], r["team_id"]) == ("Ещё", "Симферополь", SLUG, TARGET) for r in results)
    assert [r["total"] for r in results] == [8, 12.8, 18]
    assert [r["place"] for r in results] == [4, 3, 2]
    assert [r["passed"] for r in results] == [True, True, False]
    assert [r["is_additional"] for r in results] == [True, True, False]
    assert (season, page, rows) == original


def test_petersburg_target_or_changed_score_blocks_every_write():
    season, page, rows = fixture()
    wrong = copy.deepcopy(TEAMS)
    wrong[0]["facts"]["Город"] = "Санкт-Петербург"
    plan = build_repair_plan(wrong, [season], [page], rows)
    assert not plan["sources"] and plan["report"]["unresolved"]
    season["stages"][1]["games"][1]["results"][2]["total"] = 99
    plan = build_repair_plan(TEAMS, [season], [page], rows)
    assert not plan["sources"] and plan["report"]["unresolved"]


def final_rows(plan, rows):
    result = {r["_id"]: copy.deepcopy(r) for r in rows}
    for item in plan["derived"]:
        result.update({r["_id"]: r for r in item["upserts"]})
        for old in item["remove"]:
            result.pop(old["_id"])
    return list(result.values())


def test_roster_25_and_target_summary_three_games_without_blagoveshchensk():
    season, page, rows = fixture()
    plan = build_repair_plan(TEAMS, [season], [page], rows)
    updated, raw = fixed(plan, "seasons"), fixed(plan, "kvn")
    assert len(updated["teams"]) == len(raw["season_data"]["all_teams"]) == 25
    assert not any(r.get("team_id") == TEAMS[3]["_id"] for r in updated["teams"])
    assert not any(r.get("slug") == "sbornaya-blagoveshhenska" for r in raw["season_data"]["all_teams"])
    merged = final_rows(plan, rows)
    team = [r for r in merged if r.get("team_id") == TARGET]
    summary = next(r for r in team if r["kind"] == "season")
    assert summary["name"] == "Ещё" and summary["games_played"] == 3
    assert summary["best_stage_code"] == "1/2" and summary["last_stage_passed"] is False
    assert len([r for r in team if r["kind"] == "game"]) == 3
    assert not any(r.get("team_id") == TEAMS[3]["_id"] for r in merged)
    assert raw["modules"] == page["modules"]
    assert updated["winners"] == season["winners"]


def test_other_rows_and_custom_fields_are_preserved_and_replay_is_noop():
    season, page, rows = fixture()
    for row in rows:
        row["custom_review"] = {"keep": True}
    unrelated = {"_id": "other-season", "season_id": "not-vul-2007", "kind": "game", "custom": True}
    rows.append(unrelated)
    plan = build_repair_plan(TEAMS, [season], [page], rows)
    merged = final_rows(plan, rows)
    changed_ids = {r["_id"] for item in plan["derived"] for r in item["upserts"] + item["remove"]}
    before = {r["_id"]: r for r in rows}
    for row in merged:
        if row["_id"] not in changed_ids:
            assert row == before[row["_id"]]
        elif row["_id"] in before:
            assert row["custom_review"] == {"keep": True}
    second = build_repair_plan(TEAMS, [fixed(plan, "seasons")], [fixed(plan, "kvn")], merged)
    assert not second["sources"] and not second["derived"] and not second["report"]["unresolved"]


def test_replay_after_source_only_partial_apply_removes_old_placeholder_summaries():
    season, page, rows = fixture()
    plan = build_repair_plan(TEAMS, [season], [page], rows)
    resumed = build_repair_plan(TEAMS, [fixed(plan, "seasons")], [fixed(plan, "kvn")], rows)
    assert not resumed["sources"]
    assert len(resumed["derived"][0]["upserts"]) == 4
    assert len(resumed["derived"][0]["remove"]) == 3
    final = final_rows(resumed, rows)
    third = build_repair_plan(TEAMS, [fixed(plan, "seasons")], [fixed(plan, "kvn")], final)
    assert not third["sources"] and not third["derived"]


def test_foreign_games_archive_change_or_wrong_fk_require_review():
    for mode in ("raw_game", "canonical_game", "derived_game", "archive", "petersburg_fk"):
        season, page, rows = fixture()
        if mode == "raw_game":
            page["season_data"]["stages"][0]["games"][0]["teams"][0]["team_slug"] = "sbornaya-blagoveshhenska"
        elif mode == "canonical_game":
            season["stages"][0]["games"][0]["results"][0]["team_id"] = TEAMS[3]["_id"]
        elif mode == "derived_game":
            rows.append({"_id": "foreign-game", "season_id": season["_id"], "kind": "game", "team_id": TEAMS[3]["_id"]})
        elif mode == "archive":
            page["modules"][0]["data"]["content"] += "<li>Новый участник</li>"
        else:
            page["season_data"]["stages"][1]["games"][1]["teams"][2]["team_id"] = "petersburg"
        plan = build_repair_plan(TEAMS, [season], [page], rows)
        assert not plan["sources"] and not plan["derived"] and plan["report"]["unresolved"], mode
