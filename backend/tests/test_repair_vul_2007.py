"""Один сезон, один симферопольский участник, три игры; без подмены тёзкой."""
import copy

from scripts.repair_vul_2007 import ARCHIVE_PARTICIPANTS, build_repair_plan
from services.competitions import TeamLookup, build_participations, legacy_to_season


TARGET = "8edba823-7938-4855-8a94-38114bde1cba"
SLUG = "eshchyo-simferopol"
QUARTER_TEAMS = [
    ("c8200b72-3017-4f71-af18-bf61d1caa6de", "nabla", "Набла (Львов)", "Львов"),
    ("55b761fc-a894-4dbe-a47a-ad40e77918e8", "goloseevo", "Голосеево (Киев)", "Киев"),
    ("d38e382d-31c7-4e5f-8754-95ee4e102b54", "prichem-zdes-my", "Причем здесь мы", "Мариуполь"),
    ("39b0ba18-eb69-48aa-994f-20f4e2bbebf8", "uletchiki-tsi", "Улетчики ТСИ", "Рига"),
    ("52b59208-7be7-485b-b081-1dfee5fde97d", "mymry", "Мымры (Москва)", "Москва"),
    ("e4ddfdab-4713-4b64-b70d-0f974a7b4743", "dinamo-tbilisi", "«Динамо» Тбилиси", "Тбилиси"),
]
TEAMS = [
    {"_id": TARGET, "slug": SLUG, "title": "Ещё Симферополь", "facts": {"Город": "Симферополь"}},
    {"_id": "petersburg", "slug": "eshchyo", "title": "Ещё", "facts": {"Город": "Санкт-Петербург"}},
    {"_id": "other", "slug": "other", "title": "Другая команда"},
    {"_id": "35d50488-ab0a-4b90-b796-5c4b25e607bb", "slug": "sbornaya-blagoveshhenska", "title": "Сборная Благовещенска", "facts": {"Город": "Благовещенск", "Год основания": "2020"}},
    *[{"_id": f"other-{i}", "slug": f"other-{i}", "title": f"Команда {i}"} for i in range(17)],
    *[{"_id": row[0], "slug": row[1], "title": row[2], "facts": {"Город": row[3]}} for row in QUARTER_TEAMS],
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
    extra = [{"slug": f"other-{i}", "name": f"Команда {i}"} for i in range(17)]
    extra.extend({"slug": row[1], "name": row[2], "city": row[3]} for row in QUARTER_TEAMS)
    page["season_data"]["all_teams"].extend(extra)
    page["season_data"]["all_teams"].append({"slug": "sbornaya-blagoveshhenska", "name": "Сборная Благовещенска", "city": "Благовещенск"})
    page["season_data"]["stages"][0]["games"].append({"name": "Другие участники", "teams": [
        {"team_slug": ref["slug"], "team_name": ref["name"], "place": 0, "total": 0} for ref in extra]})
    page["season_data"]["stages"][1]["games"][1]["teams"].append({
        "team_slug": "dinamo-tbilisi", "team_name": "«Динамо» Тбилиси", "city": "Тбилиси", "place": 4, "total": 12.8,
        "scores": {}, "passed": False, "is_additional": False, "is_winner": False})
    page["season_data"]["stages"][1]["games"][1]["teams"].append(copy.deepcopy(other))
    page["season_data"]["stages"][1]["games"].append({"name": "Третья 1/4 финала", "date": "", "teams": [
        {"team_slug": row[1], "team_name": row[2], "city": row[3], "place": i + 1, "total": 15 if i == 0 else 0,
         "scores": {}, "passed": i < 2, "is_additional": False, "is_winner": False}
        for i, row in enumerate(QUARTER_TEAMS[:5])]})
    page["modules"].append({"id": "a3b5e300-aeaf-4445-a0d2-223dec81fb9b", "data": {"content":
        "<h3>Вторая игра</h3><p>1. Свердловск, Екатеринбург 13,6<br>2. Сборная Донецка, Донцек 13,0<br>"
        "3. Ещё, Симферополь 12,8<br>3. Динамо Тбилиси, Тбилиси 12,8<br>5. Баламутки, Николаев 11,2</p>"
        "<h3>Третья игра</h3><p>1. Набла, Львов 15<br>2. Голосеево, Киев<br>3. При чем здесь мы, Мариуполь<br>"
        "4. Улётчики ТСИ, Рига<br>5. Мымры, Москва</p>"}})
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
    assert len(resumed["derived"][0]["upserts"]) == 9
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


def test_unknown_quarter_totals_are_none_in_three_layers_and_other_fields_unchanged():
    season, page, rows = fixture()
    plan = build_repair_plan(TEAMS, [season], [page], rows)
    updated, raw = fixed(plan, "seasons"), fixed(plan, "kvn")
    game = updated["stages"][1]["games"][2]
    assert [r["total"] for r in game["results"]] == [15, None, None, None, None]
    assert [r["total"] for r in raw["season_data"]["stages"][1]["games"][2]["teams"]] == [15, None, None, None, None]
    for old, new in zip(season["stages"][1]["games"][2]["results"], game["results"]):
        assert {k: v for k, v in old.items() if k != "total"} == {k: v for k, v in new.items() if k != "total"}
    after = final_rows(plan, rows)
    derived = sorted([r for r in after if r.get("game_id") == game["id"]], key=lambda r: r["place"])
    assert [r["total"] for r in derived] == [15, None, None, None, None]


def test_nonzero_manual_total_in_any_layer_and_changed_archive_block_repair():
    for layer in ("seasons", "kvn", "participations", "archive"):
        season, page, rows = fixture()
        if layer == "seasons":
            season["stages"][1]["games"][2]["results"][1]["total"] = 14.2
        elif layer == "kvn":
            page["season_data"]["stages"][1]["games"][2]["teams"][1]["total"] = 14.2
        elif layer == "participations":
            next(r for r in rows if r.get("game_id") == season["stages"][1]["games"][2]["id"] and r.get("slug") == "goloseevo")["total"] = 14.2
        else:
            page["modules"][1]["data"]["content"] = page["modules"][1]["data"]["content"].replace("2. Голосеево, Киев", "2. Голосеево, Киев 14,2")
        before = copy.deepcopy((season, page, rows))
        plan = build_repair_plan(TEAMS, [season], [page], rows)
        assert not plan["sources"] and not plan["derived"] and plan["report"]["unresolved"], layer
        assert (season, page, rows) == before


def test_dinamo_shares_third_place_without_progress_and_manual_new_place_is_guarded():
    season, page, rows = fixture()
    plan = build_repair_plan(TEAMS, [season], [page], rows)
    quarter = fixed(plan, "seasons")["stages"][1]["games"][1]["results"]
    assert [(quarter[i]["place"], quarter[i]["passed"], quarter[i]["is_additional"]) for i in (2, 3)] == [(3, True, True), (3, False, False)]
    raw = fixed(plan, "kvn")["season_data"]["stages"][1]["games"][1]["teams"][3]
    assert raw["place"] == 3 and raw["total"] == 12.8
    after = final_rows(plan, rows)
    result = next(r for r in after if r.get("game_id") == quarter_game_id(season) and r.get("slug") == "dinamo-tbilisi")
    assert (result["place"], result["total"], result["passed"], result["is_additional"]) == (3, 12.8, False, False)
    for layer in ("seasons", "kvn", "participations"):
        season, page, rows = fixture()
        if layer == "seasons":
            season["stages"][1]["games"][1]["results"][3]["place"] = 2
        elif layer == "kvn":
            page["season_data"]["stages"][1]["games"][1]["teams"][3]["place"] = 2
        else:
            next(r for r in rows if r.get("game_id") == quarter_game_id(season) and r.get("slug") == "dinamo-tbilisi")["place"] = 2
        blocked = build_repair_plan(TEAMS, [season], [page], rows)
        assert not blocked["sources"] and blocked["report"]["unresolved"], layer


def quarter_game_id(season):
    return season["stages"][1]["games"][1]["id"]


def test_eshchyo_replay_preserves_editor_game_total_and_scores():
    season, page, rows = fixture()
    plan = build_repair_plan(TEAMS, [season], [page], rows)
    repaired = final_rows(plan, rows)
    game_id = season["stages"][0]["games"][0]["id"]
    game = next(row for row in repaired if row.get("team_id") == TARGET and row.get("game_id") == game_id)
    game.update(total=7.8, scores={"Приветствие": 4.4, "Разминка": 3.4})
    replay = build_repair_plan(TEAMS, [fixed(plan, "seasons")], [fixed(plan, "kvn")], repaired)
    assert not replay["sources"] and not replay["derived"] and not replay["report"]["unresolved"]
