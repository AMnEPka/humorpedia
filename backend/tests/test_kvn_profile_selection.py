"""A later single-profile revision must not replay unrelated historical edits."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from scripts import repair_kvn_lineup_profiles as profiles


def test_selected_profile_avoids_unrelated_sources_and_side_effects(tmp_path, monkeypatch):
    lookups = []

    class Database:
        def __getitem__(self, collection):
            assert collection == 'teams'

            async def find_one(query):
                lookups.append(query)
                assert query['slug'] == '4-tatarina'
                return {'_id': query['_id'], 'slug': query['slug'], 'modules': ['old']}

            return SimpleNamespace(find_one=find_one)

    monkeypatch.setattr(profiles, 'get_db', AsyncMock(return_value=Database()))
    monkeypatch.setattr(profiles, 'close_db', AsyncMock())
    checked_edits = []

    def edit_document(original, edits):
        checked_edits.extend(edits)
        return {'modules': ['new']}

    monkeypatch.setattr(profiles, 'edit_document', edit_document)
    apply = AsyncMock()
    unrelated_create = AsyncMock()
    unrelated_roster = AsyncMock()
    monkeypatch.setattr(profiles, 'apply_plan', apply)
    monkeypatch.setattr(profiles, 'create_content', unrelated_create)
    monkeypatch.setattr(profiles, 'import_team_rosters', unrelated_roster)
    report = tmp_path / 'plan.json'
    asyncio.run(profiles.run(report, True, slug='4-tatarina', revisions_only=True))
    assert len(lookups) == 1
    plan = json.loads(report.read_text(encoding='utf-8'))
    assert [(row['collection'], row['slug']) for row in plan] == [('teams', '4-tatarina')]
    apply.assert_awaited_once_with(report)
    unrelated_create.assert_not_awaited()
    unrelated_roster.assert_not_awaited()
    assert len(checked_edits) == 2
    assert all('previous_after_hash' in edit for edit in checked_edits)
    assert {edit['path'][-1] for edit in checked_edits} == {'events', 'content'}


def test_unknown_selected_profile_fails_before_connecting(tmp_path, monkeypatch):
    connect = AsyncMock()
    monkeypatch.setattr(profiles, 'get_db', connect)
    with pytest.raises(ValueError, match='slug'):
        asyncio.run(profiles.run(tmp_path / 'plan.json', True, slug='does-not-exist'))
    connect.assert_not_awaited()
