"""Пакет архивных модулей: guards, повтор, резервная копия и CAS."""
import copy
import hashlib
import json
import sys
from types import SimpleNamespace

from bson import ObjectId, json_util
import pytest

from scripts import restore_kvn_archive_modules as repair


def run_now(coroutine):
    """Fake I/O не приостанавливается и не требует сетевого Windows event loop."""
    try:
        coroutine.send(None)
    except StopIteration as completed:
        return completed.value
    finally:
        coroutine.close()
    raise AssertionError('Тест неожиданно запросил реальный асинхронный I/O')


def hash_modules(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def fixture():
    pages, items = {}, []
    for year, page_id in ((2009, ObjectId('69689b6886d41cb5cb0aa853')), (2010, 'page-2010')):
        before = [{'id': f'intro-{year}', 'type': 'text_block', 'order': 1,
                   'data': {'content': '<p>Вступление</p>'}}]
        after = [*copy.deepcopy(before), {'id': f'archive-{year}', 'type': 'text_block', 'order': 2,
                                        'data': {'title': 'Архив', 'content': '<p>Восстановлено</p>'}}]
        pages[str(page_id)] = {'_id': page_id, 'full_path': f'kvn/vl/{year}', 'modules': before,
                               'updated_at': 'unchanged', 'season_data': {'stages': []}}
        items.append({'id': str(page_id), 'full_path': f'kvn/vl/{year}', 'modules': after,
                      'before_modules_sha256': hash_modules(before), 'after_modules_sha256': hash_modules(after)})
    return pages, {'schema_version': 1, 'database_name': 'humorpedia_unified', 'items': items}


def matches(doc, query):
    for key, value in query.items():
        exists, current = get_path(doc, key)
        if isinstance(value, dict) and '$in' in value:
            if current not in value['$in']:
                return False
        elif isinstance(value, dict) and '$exists' in value:
            if exists != value['$exists'] or ('$eq' in value and current != value['$eq']):
                return False
        elif current != value:
            return False
    return True


def get_path(doc, path):
    for part in path.split('.'):
        if not isinstance(doc, dict) or part not in doc:
            return False, None
        doc = doc[part]
    return True, doc


def set_path(doc, path, value):
    parts = path.split('.')
    for part in parts[:-1]:
        doc = doc.setdefault(part, {})
    doc[parts[-1]] = copy.deepcopy(value)


class Database:
    """Изолированная коллекция: выполняет переданные скриптом фильтры и $set."""
    name = 'humorpedia_unified'

    def __init__(self, pages, backup=None, seasons=None):
        self.documents = copy.deepcopy(list(pages.values()))
        self.backup = backup
        self.writes = []
        self.race_at = None
        self.seasons = Database(seasons, backup) if seasons is not None else None

    def __getitem__(self, name):
        if name == 'seasons':
            assert self.seasons is not None
            return self.seasons
        assert name == 'kvn'
        return self

    async def count_documents(self, query):
        return sum(matches(doc, query) for doc in self.documents)

    async def find_one(self, query):
        return next((copy.deepcopy(doc) for doc in self.documents if matches(doc, query)), None)

    async def update_one(self, query, update):
        assert self.backup and self.backup.is_file()
        saved = json_util.loads(self.backup.read_text(encoding='utf-8'))
        assert len(saved['collections']['kvn']) == 2
        if self.race_at == len(self.writes):
            for doc in self.documents:
                if doc['_id'] == query['_id']:
                    doc['modules'][0]['data']['content'] = 'Редакторская правка'
        doc = next((doc for doc in self.documents if matches(doc, query)), None)
        if doc is None:
            return SimpleNamespace(matched_count=0)
        assert set(update) == {'$set'}
        for path, value in update['$set'].items():
            set_path(doc, path, value)
        self.writes.append(copy.deepcopy(update))
        return SimpleNamespace(matched_count=1)


def test_plan_is_pure_and_partial_replay_preserves_other_fields():
    pages, package = fixture()
    original = copy.deepcopy(pages)
    plan = repair.build_plan(pages, package)
    assert pages == original
    assert len(plan) == 2
    pages[package['items'][0]['id']]['modules'] = copy.deepcopy(package['items'][0]['modules'])
    remaining = repair.build_plan(pages, package)
    assert len(remaining) == 1
    assert str(remaining[0]['identity']['_id']) == 'page-2010'
    for item in remaining:
        pages[str(item['identity']['_id'])]['modules'] = item['after']['modules']
    assert repair.build_plan(pages, package) == []
    assert all(p['updated_at'] == 'unchanged' and p['season_data'] == {'stages': []} for p in pages.values())


@pytest.mark.parametrize('fault', ['before_hash', 'after_hash', 'path', 'identity', 'duplicate_id',
                                 'duplicate_path', 'module_id', 'schema', 'empty'])
def test_invalid_or_changed_input_is_rejected(fault):
    pages, package = fixture()
    first, second = package['items']
    if fault == 'before_hash': first['before_modules_sha256'] = '0' * 64
    elif fault == 'after_hash': first['after_modules_sha256'] = '0' * 64
    elif fault == 'path': pages[first['id']]['full_path'] = 'kvn/other'
    elif fault == 'identity': pages[first['id']]['_id'] = 'another-page'
    elif fault == 'duplicate_id': second['id'] = first['id']
    elif fault == 'duplicate_path': second['full_path'] = first['full_path']
    elif fault == 'module_id':
        first['modules'].append(copy.deepcopy(first['modules'][0]))
        first['after_modules_sha256'] = hash_modules(first['modules'])
    elif fault == 'schema': package['schema_version'] = 2
    else: package['items'] = []
    with pytest.raises(ValueError):
        repair.build_plan(pages, package)


def test_backup_keeps_bson_ids_and_only_modules_are_written(tmp_path):
    pages, package = fixture()
    backup = tmp_path / 'before.json'
    db = Database(pages, backup)
    run_now(repair.apply_plan(db, repair.build_plan(pages, package), backup))
    saved = json_util.loads(backup.read_text(encoding='utf-8'))
    assert saved['collections']['kvn'] == list(pages.values())
    assert len(db.writes) == 2
    assert all(set(w['$set']) == {'modules'} for w in db.writes)
    for actual, before, spec in zip(db.documents, pages.values(), package['items']):
        assert actual == {**before, 'modules': spec['modules']}


@pytest.mark.parametrize('fault', ['modules', 'duplicate_path', 'duplicate_id', 'existing_backup'])
def test_preflight_failure_writes_nothing(tmp_path, fault):
    pages, package = fixture()
    backup = tmp_path / 'before.json'
    db = Database(pages, backup)
    if fault == 'modules': db.documents[1]['modules'] = []
    elif fault == 'duplicate_path': db.documents.append({**db.documents[0], '_id': 'duplicate'})
    elif fault == 'duplicate_id':
        db.documents.append({**db.documents[0], '_id': str(db.documents[0]['_id']), 'full_path': 'different'})
    else: backup.write_text('keep', encoding='utf-8')
    with pytest.raises((RuntimeError, FileExistsError)):
        run_now(repair.apply_plan(db, repair.build_plan(pages, package), backup))
    assert db.writes == []
    if fault == 'existing_backup': assert backup.read_text() == 'keep'
    else: assert not backup.exists()


def test_cas_rejects_race_after_backup(tmp_path):
    pages, package = fixture()
    backup = tmp_path / 'before.json'
    db = Database(pages, backup)
    db.race_at = 1
    with pytest.raises(RuntimeError):
        run_now(repair.apply_plan(db, repair.build_plan(pages, package), backup))
    assert len(db.writes) == 1
    assert db.documents[1]['modules'][0]['data']['content'] == 'Редакторская правка'


@pytest.mark.parametrize('mode', ['dry', 'apply', 'replay', 'partial_failure', 'wrong_db', 'wrong_package_db'])
def test_run_guards_database_and_invalidates_cache_after_apply(tmp_path, monkeypatch, mode):
    from utils import database

    pages, package = fixture()
    backup = tmp_path / 'before.json'
    db = Database(pages, backup)
    if mode == 'wrong_db': db.name = 'production'
    elif mode == 'wrong_package_db': package['database_name'] = 'production'
    elif mode == 'replay':
        for doc, spec in zip(db.documents, package['items']): doc['modules'] = copy.deepcopy(spec['modules'])
    elif mode == 'partial_failure': db.race_at = 1
    events = []

    async def get_db(): return db
    async def close_db(): events.append('closed')
    async def invalidate(actual):
        assert actual is db
        events.append('cache')

    monkeypatch.setattr(database, 'get_db', get_db)
    monkeypatch.setattr(database, 'close_db', close_db)
    monkeypatch.setitem(sys.modules, 'services.cache', SimpleNamespace(
        cache_service=SimpleNamespace(invalidate_everywhere=invalidate)))
    package_path = tmp_path / 'package.json'
    package_path.write_text(json.dumps(package, ensure_ascii=False), encoding='utf-8')
    call = repair.run(package_path, None if mode == 'dry' else backup)
    if mode in ('wrong_db', 'wrong_package_db', 'partial_failure'):
        with pytest.raises((ValueError, RuntimeError)): run_now(call)
    else: run_now(call)
    if mode == 'wrong_package_db': assert events == []
    else: assert events[-1] == 'closed'
    assert ('cache' in events) == (mode in ('apply', 'replay', 'partial_failure'))
    if mode in ('dry', 'wrong_db', 'wrong_package_db', 'replay'):
        assert db.writes == [] and not backup.exists()


def season_fixture():
    pages, package = fixture()
    first = package['items'][0]
    page = pages[first['id']]
    page['poster'] = 'wrong.jpg'
    page['season_data'] = {'metadata': {'year': 2008}, 'stages': [{'name': 'preserve', 'games': []}]}
    first['page_fields'] = {
        'poster': {'before': 'wrong.jpg', 'after': None},
        'season_data.metadata': {'before': {'year': 2008}, 'after': {'year': 2009}},
        'season_data.jury': {'before': None, 'before_exists': False, 'after': ['Подтверждено']},
    }
    first['season_id'] = 'season-2009'
    first['season_fields'] = {'metadata': {'before': {'year': 2008}, 'after': {'year': 2009}}}
    seasons = {'season-2009': {'_id': 'season-2009', 'page_id': first['id'],
                               'page_path': first['full_path'], 'metadata': {'year': 2008},
                               'stages': [{'name': 'preserve', 'games': []}]}}
    return pages, package, seasons


def test_page_and_season_fields_form_one_update_per_document_and_replay():
    pages, package, seasons = season_fixture()
    plan = repair.build_plan(pages, package, seasons)
    assert [p['collection'] for p in plan] == ['kvn', 'seasons', 'kvn']
    assert set(plan[0]['after']) == {'modules', 'poster', 'season_data.metadata', 'season_data.jury'}
    assert plan[1]['after'] == {'metadata': {'year': 2009}}
    for item in plan:
        target = pages if item['collection'] == 'kvn' else seasons
        for path, value in item['after'].items(): set_path(target[str(item['identity']['_id'])], path, value)
    assert repair.build_plan(pages, package, seasons) == []
    assert seasons['season-2009']['stages'] == pages[package['items'][0]['id']]['season_data']['stages']
    assert seasons['season-2009']['stages'] == [{'name': 'preserve', 'games': []}]


def test_empty_unchanged_modules_allow_intro_and_season_number_fields_only():
    pages, package, seasons = season_fixture()
    first = package['items'][0]
    pages[first['id']]['modules'] = first['modules'] = []
    first['before_modules_sha256'] = first['after_modules_sha256'] = hash_modules([])
    pages[first['id']]['season_data'].update({'intro_html': 'wrong', 'season_number': 0})
    seasons[first['season_id']].update({'intro_html': 'wrong', 'number': 0})
    first['page_fields'].update({'season_data.intro_html': {'before': 'wrong', 'after': 'correct'},
                                 'season_data.season_number': {'before': 0, 'after': 28}})
    first['season_fields'].update({'intro_html': {'before': 'wrong', 'after': 'correct'},
                                  'number': {'before': 0, 'after': 28}})
    plan = repair.build_plan(pages, package, seasons)
    assert 'modules' not in plan[0]['after']
    assert plan[0]['after']['season_data.season_number'] == plan[1]['after']['number'] == 28


def test_apply_preserves_results_and_updates_canonical_season(tmp_path):
    pages, package, seasons = season_fixture()
    backup = tmp_path / 'before.json'
    db = Database(pages, backup, seasons)
    run_now(repair.apply_plan(db, repair.build_plan(pages, package, seasons), backup))
    saved = json_util.loads(backup.read_text(encoding='utf-8'))
    assert saved['collections']['seasons'] == list(seasons.values())
    assert len(db.writes) == 2 and len(db.seasons.writes) == 1
    assert db.seasons.documents[0] == {**seasons['season-2009'], 'metadata': {'year': 2009}}
    assert db.documents[0]['season_data']['stages'] == [{'name': 'preserve', 'games': []}]
    assert db.documents[0]['season_data']['jury'] == ['Подтверждено']


@pytest.mark.parametrize('fault', ['season_path', 'season_page_id', 'page_metadata', 'missing_became_null'])
def test_preflight_rejects_canonical_or_nested_field_race(tmp_path, fault):
    pages, package, seasons = season_fixture()
    backup = tmp_path / 'before.json'
    db = Database(pages, backup, seasons)
    if fault == 'season_path':
        db.seasons.documents.append({**db.seasons.documents[0], '_id': 'duplicate', 'page_id': 'different'})
    elif fault == 'season_page_id':
        db.seasons.documents.append({**db.seasons.documents[0], '_id': 'duplicate', 'page_path': 'different'})
    elif fault == 'page_metadata': db.documents[0]['season_data']['metadata'] = {'year': 'editorial'}
    else: db.documents[0]['season_data']['jury'] = None
    with pytest.raises(RuntimeError):
        run_now(repair.apply_plan(db, repair.build_plan(pages, package, seasons), backup))
    assert db.writes == db.seasons.writes == []
    assert not backup.exists()


@pytest.mark.parametrize('fault', ['forbidden_page', 'forbidden_season', 'missing', 'null_vs_missing',
                                 'season_id', 'season_page_id', 'season_path', 'field_drift'])
def test_optional_fields_reject_drift_or_unsupported_paths(fault):
    pages, package, seasons = season_fixture()
    first = package['items'][0]
    if fault == 'forbidden_page': first['page_fields']['season_data.stages'] = {'before': [], 'after': []}
    elif fault == 'forbidden_season': first['season_fields']['stages'] = {'before': [], 'after': []}
    elif fault == 'missing': del first['page_fields']['season_data.jury']['before_exists']
    elif fault == 'null_vs_missing': pages[first['id']]['season_data']['jury'] = None
    elif fault == 'season_id': seasons['season-2009']['_id'] = 'other-season'
    elif fault == 'season_page_id': seasons['season-2009']['page_id'] = 'other-page'
    elif fault == 'season_path': seasons['season-2009']['page_path'] = 'other-path'
    else: pages[first['id']]['poster'] = 'editor.jpg'
    with pytest.raises(ValueError): repair.build_plan(pages, package, seasons)
