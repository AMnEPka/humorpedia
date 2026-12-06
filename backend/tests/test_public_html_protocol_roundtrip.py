"""Native season links must point to public KVN cards and preserve protocol backlinks."""
import asyncio
from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from services import public_html
from services.public_pages import load_public_path
from tests.test_public_pages import Collection, Database, OPTIONS


def source_database(team, source_slug):
    path = "kvn/league/2020"
    legacy = {"name": "Финал", "date": "2020-12-01", "teams": [{
        "team_name": "Историческая команда (Город)", "team_slug": source_slug,
        "place": 1, "scores": {"Приветствие": 5}, "total": 5,
    }]}
    page = {"_id": "season-page", "slug": "2020", "full_path": path, "title": "Сезон 2020",
            "status": "published", "season_data": {
                "all_teams": [{"name": "Историческая команда", "slug": source_slug, "city": "Город"}],
                "winners": [{"name": "Историческая команда", "slug": source_slug}],
                "stages": [{"name": "Финал", "games": [legacy]}],
            }}
    canonical = {"_id": "season-id", "page_collection": "kvn", "page_id": "season-page",
                 "stages": [{"name": "Финал", "games": [
                     {"id": "canonical-game", "name": "Финал", "date": "2020-12-01"}]}]}
    participations = [
        {"_id": "season-row", "team_id": "team-id", "kind": "season", "season_status": "published",
         "season_id": "season-id", "tournament_id": "league", "season_year": 2020,
         "season_title": "Сезон 2020", "season_path": path, "best_stage_code": "final"},
        {"_id": "game-row", "team_id": "team-id", "kind": "game", "season_status": "published",
         "season_id": "season-id", "tournament_id": "league", "season_year": 2020,
         "game_id": "canonical-game", "game_name": "Финал", "stage_name": "Финал",
         "date": "2020-12-01", "place": 1, "total": 5},
    ]
    return Database(kvn=Collection([page]), seasons=Collection([canonical]),
                    teams=Collection([team] if team else []), participations=Collection(participations),
                    tournaments=Collection([{"_id": "league", "title": "Лига", "page_path": "kvn/league"}]))


@pytest.fixture(autouse=True)
def anonymous_enrichment(monkeypatch):
    monkeypatch.setattr(public_html.LinkResolver, "resolve_document", AsyncMock(side_effect=lambda doc: doc))
    monkeypatch.setattr(public_html, "decorate_document", AsyncMock(side_effect=lambda doc: doc))


@pytest.mark.parametrize("team,source_slug", [
    (None, "missing"),
    ({"_id": "team-id", "slug": "hidden", "title": "Скрытая карточка", "status": "archived"}, "hidden"),
    ({"_id": "team-id", "slug": "known", "title": "Другая карточка", "status": "published"}, "team-id"),
    ({"_id": "team-id", "slug": "show-team", "title": "Команда шоу", "show_id": "show",
      "status": "published"}, "show-team"),
    ({"_id": "team-id", "slug": "known", "title": "Карточка", "status": "published"}, None),
])
def test_unavailable_native_team_targets_keep_historical_text_without_a_link(team, source_slug):
    async def check():
        database = source_database(team, source_slug)
        before = deepcopy(dict(database))
        page = await load_public_path(database, "/kvn/league/2020", options=OPTIONS)
        html = public_html.render_html_page(page)
        assert 'id="game-canonical-game"' in html
        assert "Историческая команда" in html and "Город" in html
        assert "/kvn/teams/" not in html
        results = next(block for block in page.blocks if block.heading == "Результаты")
        assert tuple(map(str, results.table[1])) == ("1", "Историческая команда", "", "5", "5", "")
        for name, collection in database.items():
            assert collection.documents == before[name].documents
    asyncio.run(check())


@pytest.mark.parametrize("status", ["published", "draft", None, ""])
def test_public_native_season_team_and_same_protocol_remain_linked(status):
    async def check():
        database = source_database({"_id": "team-id", "slug": "known", "title": "Текущее название",
                                    "status": status, "show_id": None}, "known")
        season = await load_public_path(database, "/kvn/league/2020", options=OPTIONS)
        html = public_html.render_html_page(season)
        assert 'id="game-canonical-game"' in html
        assert html.count('<a href="/kvn/teams/known">Историческая команда</a>') >= 3
        team = await load_public_path(database, "/kvn/teams/known", options=OPTIONS)
        team_html = public_html.render_html_page(team)
        assert 'href="/kvn/league/2020#game-canonical-game"' in team_html
        assert 'href="/kvn/league/2020"' in team_html
    asyncio.run(check())
