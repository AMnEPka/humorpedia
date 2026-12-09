import asyncio

import pytest


@pytest.mark.parametrize("kind", ["people", "teams", "shows"])
@pytest.mark.parametrize("parameters,expected", [({}, "popular"), ({"sort": "alphabet"}, None), ({"sort": "popular"}, "popular")])
def test_public_catalog_sort_defaults_and_explicit_alphabet(monkeypatch, kind, parameters, expected):
    from services import public_reads

    async def reader(database, name, **arguments):
        assert name == kind
        assert arguments.get("sort") == expected
        assert (arguments["skip"], arguments["limit"]) == ((12, 12) if kind == "shows" else (24, 24))
        return {"items": [], "total": 0}

    monkeypatch.setattr(public_reads, "invoke_public_read", reader)
    assert asyncio.run(public_reads.read_directory(object(), kind, page=2, parameters=parameters))["items"] == []


@pytest.mark.parametrize("team_type,sort,expected", [
    ("kvn", "popular", "kvn_popular"), ("kvn", None, None),
    ("igra", "popular", "popular"), (None, "popular", "popular"),
])
def test_only_kvn_catalog_uses_major_league_popularity(monkeypatch, team_type, sort, expected):
    from unittest.mock import AsyncMock
    from routes import content_teams
    from services.cache import CacheService
    from services.public_reads import invoke_public_read

    async def list_items(*args, **kwargs):
        assert kwargs.get("sort") == expected
        return {"items": [], "total": 0}

    monkeypatch.setattr(content_teams, "get_current_user", AsyncMock(return_value=None))
    monkeypatch.setattr(content_teams, "list_alphabetical_content", list_items)
    monkeypatch.setattr(content_teams, "attach_show_info", AsyncMock())
    monkeypatch.setattr(content_teams, "teams_filter_options", AsyncMock(return_value={}))
    monkeypatch.setattr(content_teams, "cache_service", CacheService())
    assert asyncio.run(invoke_public_read(object(), "teams", team_type=team_type, sort=sort))["items"] == []


def test_team_popularity_cache_and_sort_share_one_shuffle_slot(monkeypatch):
    from unittest.mock import AsyncMock
    from routes import content_teams
    from services.cache import CacheService
    from services.public_reads import invoke_public_read

    slots = iter([10, 10, 11])
    shuffle_slots = []

    async def list_items(*args, **kwargs):
        shuffle_slots.append(kwargs["shuffle_slot"])
        return {"items": [{"_id": str(kwargs["shuffle_slot"])}], "total": 1}

    cache = CacheService()
    monkeypatch.setattr(content_teams, "get_current_user", AsyncMock(return_value=None))
    monkeypatch.setattr(content_teams, "catalog_shuffle_slot", lambda: next(slots))
    monkeypatch.setattr(content_teams, "list_alphabetical_content", list_items)
    monkeypatch.setattr(content_teams, "attach_show_info", AsyncMock())
    monkeypatch.setattr(content_teams, "teams_filter_options", AsyncMock(return_value={}))
    monkeypatch.setattr(content_teams, "cache_service", cache)

    first = asyncio.run(invoke_public_read(object(), "teams", team_type="kvn", sort="popular"))
    repeated = asyncio.run(invoke_public_read(object(), "teams", team_type="kvn", sort="popular"))
    second = asyncio.run(invoke_public_read(object(), "teams", team_type="kvn", sort="popular"))
    assert first["items"] == [{"_id": "10"}]
    assert repeated == first
    assert second["items"] == [{"_id": "11"}]
    assert shuffle_slots == [10, 11]
