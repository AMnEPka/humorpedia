"""Synthetic digest acceptance: real services, in-memory DB and forbidden I/O."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace, ModuleType
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from test_telegram_editorial import matches as basic_matches, assign, original
from services import telegram_editorial as editor
from services import telegram_digest as digest
from services.source_registry import canonical_url


def matches(row, query):
    for key, wanted in query.items():
        if isinstance(wanted, dict) and any(op in wanted for op in ('$gt', '$gte', '$lt', '$lte')):
            found = row.get(key)
            if found is None:
                return False
            if '$gt' in wanted and not found > wanted['$gt']:
                return False
            if '$gte' in wanted and not found >= wanted['$gte']:
                return False
            if '$lt' in wanted and not found < wanted['$lt']:
                return False
            if '$lte' in wanted and not found <= wanted['$lte']:
                return False
        elif not basic_matches(row, {key: wanted}):
            return False
    return True


class Cursor:
    def __init__(self, rows):
        self.rows = deepcopy(rows)

    def sort(self, fields, direction=1):
        fields = [(fields, direction)] if isinstance(fields, str) else fields
        for name, order in reversed(fields):
            self.rows.sort(key=lambda row: (name in row, row.get(name)), reverse=order < 0)
        return self

    def limit(self, count):
        self.rows = self.rows[:count]
        return self

    async def to_list(self, count):
        return deepcopy(self.rows if count is None else self.rows[:count])

    def __aiter__(self):
        async def iterate():
            for row in self.rows:
                yield deepcopy(row)
        return iterate()



class Collection:
    def __init__(self):
        self.rows, self.hook = [], None
        self.parent_unique = False

    def find(self, query, *args):
        return Cursor([row for row in self.rows if matches(row, query)])

    async def find_one(self, query, *args):
        return next((deepcopy(row) for row in self.rows if matches(row, query)), None)

    async def create_index(self, keys, **options):
        assert keys == [('source.url', 1)] and options['unique'] is True
        assert options['partialFilterExpression'] == {'telegram_digest_parent': True}
        self.parent_unique = True
        return options['name']

    def unique_parent(self, candidate):
        if self.parent_unique and candidate.get('telegram_digest_parent') is True:
            if any(row['_id'] != candidate['_id'] and row.get('telegram_digest_parent') is True
                   and row['source']['url'] == candidate['source']['url'] for row in self.rows):
                raise DuplicateKeyError('digest URL already reserved')

    async def insert_one(self, row):
        if any(old['_id'] == row['_id'] for old in self.rows):
            raise DuplicateKeyError('duplicate')
        self.unique_parent(row)
        self.rows.append(deepcopy(row))

    async def find_one_and_update(self, query, operation, **kwargs):
        if self.hook:
            hook, self.hook = self.hook, None
            hook(self, query, operation)
        ordered = list(self.rows)
        for name, direction in reversed(kwargs.get('sort') or []):
            ordered.sort(key=lambda row: (name in row, row.get(name)), reverse=direction < 0)
        for row in ordered:
            if matches(row, query):
                changed = deepcopy(row)
                for key, value in operation.get('$set', {}).items():
                    assign(changed, key, value)
                for key, value in operation.get('$inc', {}).items():
                    changed[key] = changed.get(key, 0) + value
                for key, value in operation.get('$push', {}).items():
                    changed.setdefault(key, []).append(deepcopy(value))
                for key in operation.get('$unset', {}):
                    changed.pop(key, None)
                self.unique_parent(changed)
                row.clear()
                row.update(changed)
                return deepcopy(row)
        return None

    async def update_one(self, query, operation, *, upsert=False):
        row = await self.find_one_and_update(query, operation)
        if row is None and upsert:
            row = {key: value for key, value in query.items() if not key.startswith('$') and not isinstance(value, dict)}
            row.update(deepcopy(operation.get('$setOnInsert', {})))
            row.update(deepcopy(operation.get('$set', {})))
            await self.insert_one(row)
        return SimpleNamespace(modified_count=int(row is not None))


class DB:
    def __init__(self):
        self.collections = {}

    def __getitem__(self, name):
        return self.collections.setdefault(name, Collection())

    def __getattr__(self, name):
        return self[name]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, BACKEND / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ENTRIES = [
    {'show': 'Первое шоу', 'title': 'В первом шоу вышел выпуск', 'body': 'Михаил Галустян выступил в первом шоу. Команда представила новый выпуск.'},
    {'show': 'Второе шоу', 'title': 'Второе шоу представило выпуск', 'body': 'У второго шоу вышел новый выпуск с приглашёнными участниками.'},
    {'show': 'Третье шоу', 'title': 'Третье шоу вернулось с выпуском', 'body': 'Третье шоу подготовило очередной выпуск для зрителей.'},
]


class DigestTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        async def forbidden(*args, **kwargs):
            raise AssertionError('External I/O is forbidden in digest unit tests')
        # Stub only the I/O leaves; all import/edit/approve/reject/version logic is real.
        cls.crud = SimpleNamespace(create_content=forbidden, update_content=forbidden, check_slug_unique=forbidden)
        model_package = ModuleType('models')
        model_package.__path__ = [str(BACKEND / 'models')]
        leaves = {
            'models': model_package,
            'services.crud': cls.crud,
            'services.cache': SimpleNamespace(cache_service=SimpleNamespace(invalidate_everywhere=AsyncMock())),
            'services.source_fetcher': SimpleNamespace(canonical_url=canonical_url, SourceFetcher=forbidden),
        }
        with patch.dict(sys.modules, leaves):
            cls.imports = load('digest_imports_under_test', 'services/editorial_imports.py')
        with patch.dict(sys.modules, {
                'services.editorial_imports': cls.imports,
                'utils.auth': SimpleNamespace(EDITOR_ROLES={'admin', 'editor'}, is_active_staff=lambda s: bool(s and s.get('active', True) and not s.get('banned'))),
                'utils.database': SimpleNamespace(get_db=forbidden, close_db=forbidden)}):
            cls.jobs = load('digest_jobs_under_test', 'services/telegram_jobs.py')

    def setUp(self):
        self.db = DB()
        self.item = original()
        self.item.update(source_id='zhaba', source_hash='source-hash', created_at='2026-12-24T10:00:00+00:00')
        self.item['source'] = {'url': 'https://t.me/zhabqua/123', 'title': 'Подборка выпусков'}
        self.db.editorial_imports.rows = [deepcopy(self.item)]
        self.db.users.rows = [{'_id': 'editor', 'role': 'editor', 'active': True}]
        self.db.telegram_news_state.rows = [{'_id': self.jobs.SETTINGS, 'actor': 'editor', 'since': '2026-12-01T00:00:00+00:00'}]
        self.db.telegram_news_jobs.rows = [{'_id': self.item['_id'], 'state': 'claimed', 'lease': 'lease', 'attempts': 1,
                                           'next': self.jobs.later(1200)}]
        self.db.people.rows = [{'_id': 'person', 'title': 'Михаил Галустян', 'slug': 'mikhail-galustyan', 'status': 'published'}]
        self.patches = [patch.object(editor, '_imports', return_value=self.imports), patch.object(digest, '_imports', return_value=self.imports),
                        patch.object(self.imports, 'create_content', self.create),
                        patch.object(self.imports, 'check_slug_unique', self.check_slug)]
        for active in self.patches:
            active.start()

    def tearDown(self):
        for active in reversed(self.patches):
            active.stop()

    async def create(self, collection, model, **kwargs):
        assert kwargs['db'] is self.db
        value = model.model_dump(mode='json')
        value['_id'] = value.pop('id')
        await self.db[collection].insert_one(value)
        return value

    async def check_slug(self, collection, slug, **kwargs):
        assert kwargs['db'] is self.db
        if await self.db[collection].find_one({'slug': slug}):
            raise HTTPException(409, 'slug taken')

    async def split(self, entries=None):
        return await self.jobs.work(self.db, {'action': 'digest', 'id': self.item['_id'], 'lease': 'lease', 'items': entries or ENTRIES})

    async def children(self):
        return await self.db.editorial_imports.find({'telegram_draft': True}).to_list(None)

    async def error(self, status, future):
        with self.assertRaises(HTTPException) as exc:
            await future
        self.assertEqual(exc.exception.status_code, status)

    async def test_capabilities_is_authorized_and_has_no_claim_side_effect(self):
        before = deepcopy(self.db.telegram_news_jobs.rows)
        self.assertEqual(await self.jobs.work(self.db, {'action': 'capabilities'}), {'status': 'ok', 'digest': 1})
        self.assertEqual(self.db.telegram_news_jobs.rows, before)
        self.db.users.rows[0]['active'] = False
        self.assertEqual(await self.jobs.work(self.db, {'action': 'capabilities'}), {'status': 'unavailable'})

    async def test_children_independent_publication_rejection_and_edit(self):
        self.assertEqual(await self.split(), {'status': 'ready', 'count': 3})
        children = await self.children()
        self.assertEqual(len({c['_id'] for c in children}), 3)
        self.assertEqual(len({c['payload']['slug'] for c in children}), 3)
        self.assertTrue(all(c['revision'] == 2 for c in children))
        self.assertEqual([c['payload']['related_person_ids'] for c in children], [['person'], [], []])
        parent = await self.imports.get_item(self.db, self.item['_id'])
        self.assertEqual(parent['payload'], self.item['payload'])
        self.assertEqual(parent['telegram_original']['content'], self.item['payload']['content'])
        self.assertEqual(self.db.news.rows, [])
        await editor.publish(self.db, children[0]['_id'], 2, 'editor')
        await editor.reject(self.db, children[1]['_id'], 2, 'editor')
        edited = await editor.revise(self.db, children[2]['_id'], 2, 'title', 'Редактор уточнил третий выпуск', 'editor')
        await editor.publish(self.db, edited['_id'], 3, 'editor')
        self.assertEqual(len(self.db.news.rows), 2)
        self.assertEqual(len({r['_id'] for r in self.db.news.rows}), 2)
        self.assertTrue(all(r['sources'] == [{'title': 'ЖАБА — медиа-болото', 'url': self.item['source']['url']}] for r in self.db.news.rows))
        self.assertEqual((await self.imports.get_item(self.db, children[1]['_id']))['status'], 'rejected')
        await self.error(409, self.imports.approve_item(self.db, parent['_id'], 2, 'editor'))
        await self.error(409, self.imports.reject_item(self.db, parent['_id'], 2, 'editor'))

    async def test_partial_insert_recovers_without_model_or_overwriting_children(self):
        update = self.db.editorial_imports.update_one
        calls = 0
        async def interrupted(query, operation, **kwargs):
            nonlocal calls
            if '$setOnInsert' in operation:
                calls += 1
                if calls == 2:
                    raise RuntimeError('simulated crash')
            return await update(query, operation, **kwargs)
        with patch.object(self.db.editorial_imports, 'update_one', interrupted):
            with self.assertRaises(RuntimeError):
                await self.split()
        child = (await self.children())[0]
        await editor.reject(self.db, child['_id'], 2, 'editor')
        # The desktop error report must not turn this job into an unrecoverable superseded row.
        self.assertEqual(await self.jobs.work(self.db, {'action': 'error', 'id': self.item['_id'], 'lease': 'lease'}), {'status': 'ready', 'count': 3})
        self.assertEqual(len(await self.children()), 3)
        self.assertEqual((await self.imports.get_item(self.db, child['_id']))['status'], 'rejected')
        # Also cover loss after complete=true but before marking the job ready.
        self.db.telegram_news_jobs.rows[0].update(state='claimed', next='2000-01-01T00:00:00+00:00', lease='lost')
        owner = self.db.telegram_news_state.rows[0]
        self.assertIsNone(await self.jobs.take(self.db, owner))
        self.assertEqual(self.db.telegram_news_jobs.rows[0]['state'], 'ready')
        self.assertEqual(len(await self.children()), 3)

    async def test_repeated_resume_keeps_web_edit_and_uses_frozen_manifest(self):
        await self.split()
        children = await self.children()
        payload = deepcopy(children[0]['payload'])
        payload['title'] = 'Правка в веб-редакторе'
        command = SimpleNamespace(revision=2, payload=SimpleNamespace(model_dump=lambda **kwargs: payload), target_id=None, refresh_target=False)
        edited = await self.imports.edit_item(self.db, children[0]['_id'], command, 'editor')
        parent = await self.imports.get_item(self.db, self.item['_id'])
        await digest.resume(self.db, parent, 'editor')
        self.assertEqual(await self.imports.get_item(self.db, edited['_id']), edited)
        await self.error(409, editor.revise(self.db, edited['_id'], 2, 'title', 'Устаревшая кнопка', 'editor'))
        document = {'canonical_url': self.item['source']['url'], 'kind': 'news', 'title': 'Изменившийся источник', 'body_html': '<p>Другой текст</p>'}
        found, created = await self.imports.enqueue_document(self.db, document, 'editor', entities=([], []))
        self.assertFalse(created)
        self.assertEqual(found['_id'], parent['_id'])
        self.assertEqual(len(self.db.editorial_imports.rows), 4)

    async def test_all_conflicting_sources_are_checked_after_many_valid_siblings(self):
        await self.split()
        children = await self.children()
        for child in children[:2]:
            await editor.publish(self.db, child['_id'], 2, 'editor')
        self.db.news.rows.append({'_id': 'unrelated', 'sources': [{'url': 'https://telegram.me/s/zhabqua/123?x=y'}]})
        await self.error(409, editor.publish(self.db, children[2]['_id'], 2, 'editor'))
        self.assertEqual(len(self.db.news.rows), 3)

    async def test_unverified_sibling_and_ordinary_same_url_are_blocked(self):
        await self.split()
        children = await self.children()
        self.db.news.rows.append({'_id': digest.news_id(children[0]), 'editorial_import_id': children[0]['_id'],
                                 'editorial_import_revision': 999, 'import_source_url': self.item['source']['url']})
        await self.error(409, editor.publish(self.db, children[1]['_id'], 2, 'editor'))
        self.db.news.rows.clear()
        other = deepcopy(self.item)
        other['_id'] = 'other-version'
        self.db.editorial_imports.rows.append(other)
        await self.error(409, editor.save_draft(self.db, other['_id'], 1, ENTRIES[0]['title'], ENTRIES[0]['body'], 'editor'))
        await self.error(409, self.imports.approve_item(self.db, other['_id'], 1, 'editor'))
        self.assertEqual(self.db.news.rows, [])

    async def test_partial_publication_only_blocks_own_child_changes(self):
        await self.split()
        first, second, _ = await self.children()
        values = await editor.publication_values(self.db, first)
        self.db.news.rows.append({'_id': digest.news_id(first), **values, 'editorial_import_id': first['_id'],
                                 'editorial_import_revision': 2, 'import_source_url': first['source']['url']})
        await self.error(409, editor.revise(self.db, first['_id'], 2, 'title', 'Новая версия', 'editor'))
        await self.error(409, editor.reject(self.db, first['_id'], 2, 'editor'))
        await editor.reject(self.db, second['_id'], 2, 'editor')
        await editor.publish(self.db, first['_id'], 2, 'editor')
        self.assertEqual(len(self.db.news.rows), 1)

    async def test_input_boundaries_source_identity_and_admin_race(self):
        for entries in ([ENTRIES[0]] * 2, [dict(ENTRIES[0], show='ПЕРВОЕ-шоу'), ENTRIES[0]],
                        [dict(ENTRIES[0], show='!!!')], [dict(ENTRIES[0], show='x' * 181)],
                        [dict(ENTRIES[0], show='<b>Шоу</b>')], [dict(ENTRIES[0], body='x' * 1451)],
                        [dict(ENTRIES[0], show=str(n)) for n in range(61)]):
            await self.error(422, self.split(entries))
            self.assertEqual(len(self.db.editorial_imports.rows), 1)
        self.db.editorial_imports.rows[0]['source_id'] = '24smi'
        self.db.editorial_imports.rows[0]['source']['url'] = 'https://24smi.org/news/123-test.html'
        await self.error(422, self.split())
        self.db.editorial_imports.rows = [deepcopy(self.item)]
        def race(collection, query, operation):
            collection.rows[0]['revision'] = 2
            collection.rows[0]['payload']['title'] = 'Правка администратора'
        self.db.editorial_imports.hook = race
        await self.error(409, self.split())
        self.assertNotIn('telegram_digest_parent', self.db.editorial_imports.rows[0])

    async def test_invalid_lease_and_authority_cannot_freeze_a_digest(self):
        self.assertEqual(await self.jobs.work(self.db, {'action': 'digest', 'id': self.item['_id'], 'lease': 'wrong', 'items': ENTRIES}), {'status': 'expired'})
        self.db.users.rows[0]['banned'] = True
        self.assertEqual(await self.split(), {'status': 'unavailable'})
        self.assertEqual(self.db.editorial_imports.rows, [self.item])

    async def test_skip_reason_only_stores_known_zhaba_codes(self):
        for category in ('ad', 'no_comedy'):
            self.db.telegram_news_jobs.rows[0].update(state='claimed', lease='lease', next=self.jobs.later(1200))
            request = {'action': 'skip', 'id': self.item['_id'], 'lease': 'lease', 'category': category}
            self.assertEqual(await self.jobs.work(self.db, request), {'status': 'skipped'})
            self.assertEqual(self.db.telegram_news_jobs.rows[0]['category'], category)
            self.assertEqual(self.db.editorial_imports.rows, [self.item])


if __name__ == '__main__':
    unittest.main()
