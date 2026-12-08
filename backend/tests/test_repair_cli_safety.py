"""Repair CLIs check the selected database and complete cache recovery on replay."""
import asyncio
import copy
import importlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


SCRIPTS = ("fix_first_league_2018_team_note", "backfill_membership_tags")


class _Collection:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.find_one = AsyncMock(side_effect=lambda *_args: copy.deepcopy(self.rows[0]) if self.rows else None)
        self.update_one = AsyncMock()

    def find(self, *_args):
        return SimpleNamespace(to_list=AsyncMock(return_value=copy.deepcopy(self.rows)))


class _Database:
    def __init__(self, name, documents):
        self.name = name
        self.collections = {key: _Collection(rows) for key, rows in documents.items()}

    def __getitem__(self, name):
        return self.collections[name]

    def __getattr__(self, name):
        return self.collections[name]


def _completed_database(name):
    from scripts.fix_first_league_2018_team_note import PAGE_ID, SEASON_ID, NEW_TEXT
    return _Database(name, {
        "kvn": [{"_id": PAGE_ID, "slug": "1l-2018", "full_path": "kvn/1l-kvn/1l-2018",
                 "season_data": {"intro_html": "<p>" + NEW_TEXT + "</p>"}}],
        "seasons": [{"_id": SEASON_ID, "slug": "1l-2018", "page_id": PAGE_ID,
                     "intro_html": "<p>" + NEW_TEXT + "</p>"}],
        "teams": [], "memberships": [], "people": [], "tags": [],
    })


def _bind(monkeypatch, db):
    from utils import database
    from services.cache import cache_service
    monkeypatch.setattr(database, "get_db", AsyncMock(return_value=db))
    monkeypatch.setattr(database, "close_db", AsyncMock())
    flush = AsyncMock()
    monkeypatch.setattr(cache_service, "invalidate_everywhere", flush)
    return flush


@pytest.mark.parametrize("script_name", SCRIPTS)
def test_apply_replay_does_not_write_content_or_backup_but_flushes_cache(monkeypatch, tmp_path, script_name):
    script = importlib.import_module("scripts." + script_name)
    db = _completed_database("future_copy")
    flush = _bind(monkeypatch, db)
    args = SimpleNamespace(report=tmp_path / "report.json", backup=tmp_path / "before.json",
                           apply=True, snapshot=None, expected_db="future_copy")
    asyncio.run(script.main(args))
    assert not args.backup.exists()
    for collection in db.collections.values():
        collection.update_one.assert_not_awaited()
    flush.assert_awaited_once_with(db)


@pytest.mark.parametrize("script_name", SCRIPTS)
def test_database_option_only_checks_environment_and_mismatch_writes_nothing(monkeypatch, tmp_path, script_name):
    script = importlib.import_module("scripts." + script_name)
    db = _completed_database("different_database")
    flush = _bind(monkeypatch, db)
    args = SimpleNamespace(report=tmp_path / "report.json", backup=tmp_path / "before.json",
                           apply=True, snapshot=None, expected_db="humorpedia_unified")
    with pytest.raises(ValueError, match="humorpedia_unified"):
        asyncio.run(script.main(args))
    assert db.name == "different_database"
    assert not args.report.exists() and not args.backup.exists()
    flush.assert_not_awaited()


def test_backfill_flushes_when_sync_fails_before_result_is_recorded(monkeypatch, tmp_path):
    from scripts import backfill_membership_tags as script
    db = _completed_database("humorpedia_unified")
    flush = _bind(monkeypatch, db)
    monkeypatch.setattr(script, "plan_membership_tags", lambda *_args, **_kwargs: {
        "changes": [{"team_id": "team"}], "registry_missing": [], "summary": {"teams_changed": 1},
    })
    monkeypatch.setattr(script, "sync_membership_tags", AsyncMock(side_effect=RuntimeError("after DB write")))
    args = SimpleNamespace(report=tmp_path / "report.json", backup=tmp_path / "before.json",
                           apply=True, snapshot=None, expected_db="humorpedia_unified")
    with pytest.raises(RuntimeError, match="after DB write"):
        asyncio.run(script.main(args))
    assert args.backup.exists()
    flush.assert_awaited_once_with(db)
