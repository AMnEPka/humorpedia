import pytest

from scripts.repair_kvn_team_links import build_repair_plan
from scripts.repair_kvn_team_names import load_decisions, season_fields, team_fields
from services.competitions import TeamLookup


RULES = {rule["slug"]: rule for rule in load_decisions()["teams"]}


@pytest.mark.parametrize("path, team_id, duplicate, confirmed", [
    ("1l-kvn/1l-2006", RULES["mab"]["id"], False, True),
    ("1l-kvn/1l-2007", RULES["mab"]["id"], False, False),
    ("1l-kvn/1l-2006", "other", False, False),
    ("1l-kvn/1l-2006", RULES["mab"]["id"], True, False),
])
def test_editor_confirms_only_the_reviewed_team_and_season(path, team_id, duplicate, confirmed):
    teams = [{"_id": RULES["mab"]["id"], "slug": "mab", "name": "МАБ"},
             {"_id": "other", "slug": "mab" if duplicate else "another", "name": "МАБ"}]
    page = {"_id": "page", "full_path": f"kvn/{path}", "season_data": {
        "all_teams": [{"name": "МАБ", "slug": "mab", "team_id": team_id}]}}
    report = build_repair_plan(TeamLookup(teams), [], [page], [])["report"]
    assert report["summary"]["editor_confirmed_name_refs"] == int(confirmed)
    assert len(report["unresolved"]) == int(not confirmed)
    assert not report["source_changes"]


def test_nabla_maximum_is_not_a_city_and_the_score_is_preserved():
    ref = {"team_slug": "nabla", "team_id": RULES["nabla"]["id"], "team_name": "Набла (максимум)",
           "city": "максимум", "total": 15, "scores": {"Конкурс": 15}}
    stages = [{"games": [{"teams": [ref]}]}]
    fields = season_fields({"stages": stages}, RULES, True)
    assert fields["stages"][0]["games"][0]["teams"] == [{**ref, "team_name": "Набла (Львов)", "city": "Львов"}]
    assert not season_fields(fields, RULES, True)
    ref["team_id"] = "other"
    with pytest.raises(ValueError, match="ID"):
        season_fields({"stages": stages}, RULES, True)


def test_ufa_season_name_does_not_create_a_global_alias():
    team = {"aliases": ["Редакционное название", "УФА"]}
    assert team_fields(team, RULES["ufa-pervaya-liga-2026"]) == {"aliases": ["Редакционное название"]}
    assert not team_fields({"aliases": []}, RULES["ufa-pervaya-liga-2026"])
