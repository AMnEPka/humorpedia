"""Три подтверждённых цитаты: точечные поля, drift guards и безопасный повтор."""
import asyncio
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import restore_remaining_archive_quotes as repair


def fixture():
    rows = json.loads((Path(__file__).parent / 'fixtures/remaining_archive_quotes.json').read_text(encoding='utf-8'))
    pages = {r['old_id']: r['page'] for r in rows}
    seasons = {r['old_id']: r['season'] for r in rows if r.get('season')}
    return pages, seasons, rows[-1]['archive_quote']


def set_path(doc, path, value):
    parts = path.split('.')
    for part in parts[:-1]:
        doc = doc[int(part)] if isinstance(doc, list) else doc[part]
    doc[parts[-1]] = copy.deepcopy(value)


def apply_memory(plan, pages, seasons):
    by_id = {d['_id']: d for d in [*pages.values(), *seasons.values()]}
    for item in plan:
        set_path(by_id[item['identity']['_id']], item['path'], item['after'])


def test_three_quotes_change_five_fields_and_replay_is_noop():
    pages, seasons, source = fixture()
    original = copy.deepcopy((pages, seasons))
    plan = repair.build_plan(pages, seasons, source)
    assert len(plan) == 5
    assert sorted(p['collection'] for p in plan) == ['kvn', 'kvn', 'seasons', 'seasons', 'teams']
    assert (pages, seasons) == original
    apply_memory(plan, pages, seasons)
    assert repair.build_plan(pages, seasons, source) == []
    assert seasons[1545]['intro_html'].count('<blockquote>') == 1
    assert 'Александр Масляков-младший заявил:' in seasons[1545]['intro_html']
    assert seasons[1583]['extra_sections'][0]['title'] == 'О переносе игр 1/8 финала'
    assert '23 марта' in seasons[1583]['extra_sections'][0]['html']
    assert 'https://t.me/interkvn/2505' in seasons[1583]['extra_sections'][0]['html']
    before = original[0][1273]['modules'][0]['data']['content']
    after = pages[1273]['modules'][0]['data']['content']
    assert repair.QUOTE.sub('', before) == repair.QUOTE.sub('', after)
    assert source in after


@pytest.mark.parametrize('change_index', range(5))
def test_interrupted_apply_can_resume_each_document(change_index):
    pages, seasons, source = fixture()
    plan = repair.build_plan(pages, seasons, source)
    apply_memory([plan[change_index]], pages, seasons)
    assert len(repair.build_plan(pages, seasons, source)) == 4


@pytest.mark.parametrize('target', ['intro', 'source', 'team', 'duplicate'])
def test_editorial_drift_rejected_before_any_write(target):
    pages, seasons, source = fixture()
    if target == 'intro': seasons[1545]['intro_html'] += '<p>Редакторский текст</p>'
    elif target == 'source': pages[1583]['modules'][0]['data']['content'] += '<blockquote>Другая цитата</blockquote>'
    elif target == 'team': pages[1273]['modules'][0]['data']['content'] = pages[1273]['modules'][0]['data']['content'].replace('Все сезоны', 'Иные сезоны')
    else: pages[1273]['modules'].append(copy.deepcopy(pages[1273]['modules'][0]))
    with pytest.raises(ValueError): repair.build_plan(pages, seasons, source)


def test_other_sections_and_team_fields_survive():
    pages, seasons, source = fixture()
    extra = {'title': 'Редакторское дополнение', 'html': '<p>Сохранить</p>', 'editor': 'manual'}
    for d in (pages[1583]['season_data'], seasons[1583]): d['extra_sections'].append(copy.deepcopy(extra))
    pages[1273]['tags'] = ['новый тег']
    pages[1273]['modules'].append({'id': 'other', 'type': 'text_block', 'data': {'content': 'Чужой текст'}})
    plan = repair.build_plan(pages, seasons, source)
    apply_memory(plan, pages, seasons)
    assert seasons[1583]['extra_sections'][0] == extra
    assert pages[1273]['tags'] == ['новый тег']
    assert pages[1273]['modules'][-1]['data']['content'] == 'Чужой текст'


def test_backup_precedes_updates_and_only_selected_fields_are_written(tmp_path):
    pages, seasons, source = fixture()
    plan = repair.build_plan(pages, seasons, source)
    documents = {d['_id']: d for d in [*pages.values(), *seasons.values()]}
    backup = tmp_path / 'before.json'
    writes = []

    class Collection:
        async def find_one(self, query):
            return documents[query['_id']]

        async def update_one(self, query, update):
            assert backup.exists()
            assert len(update['$set']) == 1
            assert set(update) == {'$set'}
            assert plan[len(writes)]['path'] in update['$set']
            writes.append(update)
            return SimpleNamespace(matched_count=1)

    class Database:
        def __getitem__(self, name): return Collection()

    asyncio.run(repair.apply_plan(Database(), plan, backup))
    saved = json.loads(backup.read_text())
    assert len(saved['changes']) == len(writes) == 5
    assert sum(len(v) for v in saved['collections'].values()) == 5


def test_preflight_drift_makes_no_backup_or_writes(tmp_path):
    pages, seasons, source = fixture()
    plan = repair.build_plan(pages, seasons, source)
    backup = tmp_path / 'before.json'

    class Collection:
        async def find_one(self, query): return None
        async def update_one(self, *args): raise AssertionError('must not write')

    class Database:
        def __getitem__(self, name): return Collection()

    with pytest.raises(RuntimeError): asyncio.run(repair.apply_plan(Database(), plan, backup))
    assert not backup.exists()


def test_database_guard_defaults_to_unified_and_allows_explicit_copy(monkeypatch):
    from services import modx_dump
    from utils import database

    pages, seasons, source = fixture()
    documents = {d['_id']: d for d in [*pages.values(), *seasons.values()]}

    class Collection:
        async def find_one(self, query): return documents.get(query['_id'])

    class Database:
        name = 'isolated-rehearsal'
        def __getitem__(self, name): return Collection()
        @property
        def seasons(self): return Collection()

    async def get_db(): return Database()
    async def close_db(): pass

    monkeypatch.setattr(database, 'get_db', get_db)
    monkeypatch.setattr(database, 'close_db', close_db)
    monkeypatch.setattr(modx_dump, 'load_modx_site', lambda path: SimpleNamespace(
        migx_sections=lambda rid: [{'title': 'История команды', 'content': source}]))
    with pytest.raises(ValueError, match='ожидалась humorpedia_unified'):
        asyncio.run(repair.run(Path('unused.sql'), None))
    asyncio.run(repair.run(Path('unused.sql'), None, expected_db='isolated-rehearsal'))
