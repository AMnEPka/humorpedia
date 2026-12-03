import pytest

from scripts import remove_unplayed_vul_roster_entries as repair


@pytest.mark.parametrize("reference", ["Бомбалейла", "bombaleila", {"team_id": "old"}])
def test_additional_entry_prevents_removing_team_from_roster(monkeypatch, reference):
    year, slug, name, city, founding, archive_entry = repair.RULES[-1]
    monkeypatch.setattr(repair, "RULES", [repair.RULES[-1]])
    path = f"kvn/vul/vul-{year}"
    team = {"_id": "old", "slug": slug, "title": name, "facts": {"Год основания": founding}}
    season = {"_id": "season", "page_id": "page", "page_path": path, "tournament_slug": "vul",
              "teams": [{"team_id": "old", "slug": slug, "name": name, "city": city, "had_city": True, "extra": {}}],
              "stages": [{"additional_teams": [reference], "games": []}]}
    page = {"_id": "page", "full_path": path, "season_data": {"all_teams": [], "stages": []},
            "modules": [{"title": "Состав участников", "data": {"content": archive_entry}}]}
    with pytest.raises(ValueError, match="отдельная ссылка"):
        repair.build_plan([team], [season], [page], [])
