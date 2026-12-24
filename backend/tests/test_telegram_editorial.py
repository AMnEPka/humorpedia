"""Domain tests plus opt-in real MongoDB/CRUD integration (SOURCE_IMPORT_INTEGRATION=1).

Standalone unit run: python -B backend/tests/test_telegram_editorial.py.
The integration class always uses a new humorpedia_telegram_test_<uuid> DB.
"""
from copy import deepcopy
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid


BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
try:
    from fastapi import HTTPException
    API_STUB = None
except ModuleNotFoundError:
    class HTTPException(Exception):
        def __init__(self, status_code, detail):
            self.status_code, self.detail = status_code, detail
            super().__init__(detail)
    API_STUB = SimpleNamespace(HTTPException=HTTPException)

spec = importlib.util.spec_from_file_location('telegram_editorial_under_test', BACKEND / 'services/telegram_editorial.py')
domain = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'fastapi': API_STUB} if API_STUB is not None else {}):
    spec.loader.exec_module(domain)


def values(document, path):
    if not path:
        return [document]
    if isinstance(document, list):
        return [value for row in document for value in values(row, path)]
    if not isinstance(document, dict) or path[0] not in document:
        return []
    return values(document[path[0]], path[1:])


def matches(document, query):
    for key, wanted in query.items():
        if key == '$and':
            if not all(matches(document, alternative) for alternative in wanted):
                return False
            continue
        if key == '$or':
            if not any(matches(document, alternative) for alternative in wanted):
                return False
            continue
        found = values(document, key.split('.'))
        if isinstance(wanted, dict) and any(k.startswith('$') for k in wanted):
            for operator, compare in [('$gt', lambda a, b: a > b), ('$gte', lambda a, b: a >= b), ('$lt', lambda a, b: a < b), ('$lte', lambda a, b: a <= b)]:
                if operator in wanted and not any(compare(value, wanted[operator]) for value in found):
                    return False
            if '$exists' in wanted and bool(found) != wanted['$exists']:
                return False
            if '$ne' in wanted and any(v == wanted['$ne'] for v in found):
                return False
            if '$in' in wanted and not any(v in wanted['$in'] for v in found):
                return False
            if '$regex' in wanted and not any(isinstance(v, str) and re.search(wanted['$regex'], v, re.I if 'i' in wanted.get('$options', '') else 0) for v in found):
                return False
        elif not (wanted is None and not found) and not any(v == wanted for v in found):
            return False
    return True


def assign(document, key, value):
    bits = key.split('.')
    for bit in bits[:-1]:
        document = document.setdefault(bit, {})
    document[bits[-1]] = deepcopy(value)


class Cursor:
    def __init__(self, rows):
        self.rows = rows

    def limit(self, size):
        self.rows = self.rows[:size]
        return self

    async def to_list(self, length):
        return deepcopy(self.rows if length is None else self.rows[:length])


class Collection:
    def __init__(self, db, name, rows=()):
        self.db, self.name, self.rows, self.hook = db, name, deepcopy(list(rows)), None

    async def find_one(self, query, *args):
        return next((deepcopy(row) for row in self.rows if matches(row, query)), None)

    def find(self, query):
        return Cursor([row for row in self.rows if matches(row, query)])

    async def insert_one(self, document):
        self.db.writes.append(self.name)
        self.rows.append(deepcopy(document))

    async def find_one_and_update(self, query, operation, **kwargs):
        if self.hook:
            hook, self.hook = self.hook, None
            hook(self)
        for row in self.rows:
            if not matches(row, query):
                continue
            for key, value in operation.get('$set', {}).items():
                assign(row, key, value)
            for key, value in operation.get('$inc', {}).items():
                row[key] = row.get(key, 0) + value
            for key, value in operation.get('$push', {}).items():
                row.setdefault(key, []).append(deepcopy(value))
            for key in operation.get('$unset', {}):
                row.pop(key, None)
            self.db.writes.append(self.name)
            return deepcopy(row)
        return None


class DB:
    def __init__(self, item):
        self.writes = []
        self.collections = {'editorial_imports': Collection(self, 'editorial_imports', [item])}

    def __getitem__(self, name):
        if name not in self.collections:
            self.collections[name] = Collection(self, name)
        return self.collections[name]

    def __getattr__(self, name):
        return self[name]


def original():
    return {'_id': 'source-item', 'kind': 'news', 'source_id': '24smi', 'status': 'pending', 'revision': 1,
            'source': {'url': 'https://24smi.org/news/123-project.html', 'title': 'Оригинальный заголовок'}, 'target_id': None,
            'payload': {'title': 'Оригинальный заголовок', 'slug': '123-project',
                        'content': '<p>Комик рассказал о подготовке новой программы. Он назвал участников и сообщил подробности съёмок. Организаторы объяснили, как проходили репетиции и обсуждение сценария.</p>',
                        'excerpt': 'Исходный анонс, который не нужно переносить.', 'bio': {}, 'full_name': '',
                        'related_person_ids': [], 'related_show_ids': []}, 'audit': []}


TITLE = 'Комик представил новую программу'
BODY = 'Михаил Галустян рассказал о новой программе. Организаторы готовят её к показу зрителям.'


class FakeImports:
    def __init__(self):
        self.approvals = 0

    async def get_item(self, db, identity):
        item = await db.editorial_imports.find_one({'_id': identity})
        if item is None:
            raise HTTPException(404, 'Материал не найден')
        return item

    async def ensure_not_partially_published(self, db, item):
        if any(n.get('editorial_import_id') == item['_id'] and n.get('editorial_import_revision') == item['revision'] for n in db.news.rows):
            raise HTTPException(409, 'Уже записано')

    async def approve_item(self, db, identity, revision, actor, *, claim_id=None):
        self.approvals += 1
        item = await self.get_item(db, identity)
        if item['status'] == 'accepted' and item['revision'] == revision:
            return item
        if item['status'] != 'pending':
            raise HTTPException(409, 'Неверный статус')
        value = await domain.publication_values(db, item)
        news = {'_id': str(uuid.uuid5(uuid.NAMESPACE_URL, item['source']['url'])), 'title': item['payload']['title'],
                'status': 'published', **value, 'import_source_url': item['source']['url'],
                'editorial_import_id': identity, 'editorial_import_revision': revision}
        await db.news.insert_one(news)
        return await db.editorial_imports.find_one_and_update({'_id': identity, 'revision': revision}, {'$set': {'status': 'accepted'}, '$unset': {'review_claim': ''}})

    async def reject_item(self, db, identity, revision, actor, *, claim_id=None):
        item = await self.get_item(db, identity)
        if item['status'] == 'rejected' and item['revision'] == revision:
            return item
        await self.ensure_not_partially_published(db, item)
        return await db.editorial_imports.find_one_and_update({'_id': identity, 'revision': revision}, {'$set': {'status': 'rejected'}, '$unset': {'review_claim': ''}})


class TelegramDomainTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.db, self.imports = DB(original()), FakeImports()
        self.patches = [patch.object(domain, '_imports', return_value=self.imports)]
        try:
            import pymongo
        except ModuleNotFoundError:
            self.patches.append(patch.dict(sys.modules, {'pymongo': SimpleNamespace(ReturnDocument=SimpleNamespace(AFTER=True))}))
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()

    async def save(self, **kwargs):
        item = await domain.save_draft(self.db, 'source-item', kwargs.get('revision', 1), kwargs.get('title', TITLE), kwargs.get('body', BODY), 'telegram:editor')
        if domain.review_claims.active(item) is None:
            item = await domain.review_claims.claim(self.db, item['_id'], item['revision'], 'telegram:editor')
        return item

    async def error(self, status, awaitable):
        with self.assertRaises(HTTPException) as exc:
            await awaitable
        self.assertEqual(exc.exception.status_code, status)

    async def test_save_is_private_atomic_and_keeps_original_without_excerpt_copy(self):
        item = await self.save()
        self.assertEqual(item['revision'], 2)
        self.assertIs(item['telegram_draft'], True)
        self.assertEqual(item['status'], 'pending')
        self.assertEqual(item['telegram_original'], {k: original()['payload'][k] for k in ('title', 'content', 'excerpt')})
        self.assertEqual(domain.source_text(item), domain.body_text(original()))
        self.assertEqual(domain.body_text(item), BODY)
        self.assertEqual(item['payload']['excerpt'], '')
        self.assertEqual(self.db.news.rows, [])
        self.assertEqual(self.imports.approvals, 0)

    async def test_same_save_and_revision_retry_do_not_write_twice(self):
        saved = await self.save()
        writes = list(self.db.writes)
        self.assertEqual(await self.save(), saved)
        self.assertEqual(self.db.writes, writes)
        revised = await domain.revise(self.db, saved['_id'], 2, 'body', 'Редактор уточнил сведения о новой программе.', 'telegram:editor')
        writes = list(self.db.writes)
        repeated = await domain.revise(self.db, saved['_id'], 2, 'body', domain.body_text(revised), 'telegram:editor')
        self.assertEqual(repeated['payload'], revised['payload'])
        self.assertEqual(repeated['revision'], revised['revision'])
        self.assertEqual(repeated['review_claim']['id'], revised['review_claim']['id'])
        self.assertGreaterEqual(repeated['review_claim']['until'], revised['review_claim']['until'])
        self.assertEqual(revised['revision'], 3)
        self.assertEqual(self.db.news.rows, [])

    async def test_admin_revision_and_payload_race_are_not_overwritten(self):
        self.db.editorial_imports.rows[0]['revision'] = 2
        await self.error(409, self.save(revision=2))
        self.assertEqual(self.db.writes, [])
        self.db = DB(original())
        def concurrent(collection):
            collection.rows[0]['revision'] = 2
            collection.rows[0]['payload']['title'] = 'Правка админки'
        self.db.editorial_imports.hook = concurrent
        await self.error(409, self.save())
        row = self.db.editorial_imports.rows[0]
        self.assertNotIn('telegram_draft', row)
        self.assertNotIn('telegram_original', row)
        self.assertEqual(row['payload']['title'], 'Правка админки')

    async def test_title_revision_preserves_admin_body_and_bindings_exactly(self):
        await self.save()
        item = self.db.editorial_imports.rows[0]
        item['revision'] += 1
        item['payload']['content'] = '<p><strong>Редакторский текст</strong></p>'
        item['payload']['related_person_ids'] = ['person-from-admin']
        await self.error(409, domain.revise(self.db, item['_id'], 2, 'title', 'Старый callback', 'telegram:editor'))
        saved = await domain.revise(self.db, item['_id'], 3, 'title', 'Текущая правка заголовка', 'telegram:editor')
        self.assertEqual(saved['payload']['content'], '<p><strong>Редакторский текст</strong></p>')
        self.assertEqual(saved['payload']['related_person_ids'], ['person-from-admin'])

    async def test_only_explicit_publish_creates_one_news_with_one_structured_source(self):
        saved = await self.save()
        self.assertEqual(len(self.db.news.rows), 0)
        accepted = await domain.publish(self.db, saved['_id'], 2, 'telegram:editor')
        again = await domain.publish(self.db, saved['_id'], 2, 'telegram:editor')
        self.assertEqual(accepted, again)
        self.assertEqual(len(self.db.news.rows), 1)
        news = self.db.news.rows[0]
        self.assertEqual(news['sources'], [{'title': '24СМИ', 'url': original()['source']['url']}])
        self.assertEqual(news['excerpt'], '')
        self.assertNotIn('Источник:', news['content'])
        self.assertNotIn(original()['source']['url'], news['content'])
        self.assertNotIn('telegram_original', news)

    async def test_rejection_and_stale_publish_cannot_publish(self):
        await self.error(409, domain.publish(self.db, 'source-item', 1, 'telegram:editor'))
        saved = await self.save()
        await self.error(409, domain.publish(self.db, 'source-item', 1, 'telegram:editor'))
        rejected = await domain.reject(self.db, saved['_id'], 2, 'telegram:editor')
        self.assertEqual(await domain.reject(self.db, saved['_id'], 2, 'telegram:editor'), rejected)
        await self.error(409, domain.publish(self.db, saved['_id'], 2, 'telegram:editor'))
        self.assertEqual(self.db.news.rows, [])
        self.assertEqual(self.imports.approvals, 0)

    async def test_raw_import_can_be_rejected_without_generating_any_draft(self):
        rejected = await domain.reject(self.db, 'source-item', 1, 'telegram:editor')
        self.assertEqual(rejected['status'], 'rejected')
        self.assertNotIn('telegram_draft', rejected)
        self.assertEqual(self.db.news.rows, [])

    async def test_sources_kind_targets_and_nonpristine_imports_are_blocked(self):
        for changes in ({'source_id': 'gostandup'}, {'kind': 'biography'}, {'target_id': 'existing'}, {'status': 'conflict'}, {'status': 'accepted'}):
            self.db = DB({**original(), **changes})
            await self.error(409 if 'target_id' in changes or 'status' in changes else 422, self.save())
            self.assertEqual(self.db.writes, [])
        self.db = DB(original())
        self.db.editorial_imports.rows[0]['source']['url'] = 'https://24smi.org/celebrity/123-project.html'
        await self.error(422, self.save())

    async def test_lengths_plain_text_urls_site_name_and_full_copy(self):
        for title, body in [('x' * 181, BODY), (TITLE, 'x' * 1451), ('', BODY), (TITLE, '<script>alert(1)</script>'),
                            (TITLE, 'Смотрите https://example.org/new'), (TITLE, 'Материал example.org'),
                            ('\u042e\u043c\u043e\u0440\u043f\u0435\u0434\u0438\u044f сообщает', BODY),
                            (TITLE, domain.source_text(original())), (TITLE, domain.source_text(original()) + ' Добавим вывод.'),
                            (TITLE, 'Скрытая\u200bссылка')]:
            self.db = DB(original())
            await self.error(422, self.save(title=title, body=body))
            self.assertEqual(self.db.writes, [])
        self.db = DB(original())
        self.assertEqual(len((await self.save(title='я' * 180, body='т' * 1450))['payload']['title']), 180)

    async def test_source_url_reuse_aliases_and_structured_sources_are_blocked(self):
        for news in ({'import_source_url': original()['source']['url']},
                     {'sources': [{'title': 'Источник', 'url': 'https://www.24smi.org/news/123-project.html?utm_source=x'}]}):
            self.db = DB(original())
            self.db.news.rows.append({'_id': 'other', 'status': 'published', **news})
            await self.error(409, self.save())
            self.assertEqual(self.db.writes, [])
        self.db = DB(original())
        await self.save()
        self.db.news.rows.append({'_id': 'other', 'status': 'published', 'import_source_url': original()['source']['url']})
        await self.error(409, domain.publish(self.db, 'source-item', 2, 'telegram:editor'))

    async def test_only_exact_public_bound_names_get_valid_internal_links(self):
        await self.save(body='Михаил Галустян рассказал о шоу «Импровизация».')
        item = self.db.editorial_imports.rows[0]
        item['payload']['related_person_ids'] = ['person']
        item['payload']['related_show_ids'] = ['show']
        self.db.people.rows.append({'_id': 'person', 'title': 'Михаил Галустян', 'slug': 'mikhail-galustyan', 'status': 'published'})
        self.db.shows.rows.append({'_id': 'show', 'title': 'Импровизация', 'full_path': 'improv', 'status': 'published'})
        value = await domain.publication_values(self.db, item)
        self.assertIn('<a href="/people/mikhail-galustyan">Михаил Галустян</a>', value['content'])
        self.assertIn('<a href="/shows/improv">Импровизация</a>', value['content'])
        self.db.people.rows[0]['status'] = 'draft'
        await self.error(422, domain.publication_values(self.db, item))

    async def test_ambiguous_names_unquoted_oneword_show_and_inflections_are_not_linked(self):
        await self.save(body='Михаила Галустяна интересует Импровизация и новая программа.')
        item = self.db.editorial_imports.rows[0]
        item['payload']['related_person_ids'] = ['person']
        item['payload']['related_show_ids'] = ['show']
        self.db.people.rows.append({'_id': 'person', 'title': 'Михаил Галустян', 'slug': 'mikhail-galustyan', 'status': 'published'})
        self.db.shows.rows.append({'_id': 'show', 'title': 'Импровизация', 'full_path': 'improv', 'status': 'published'})
        self.assertNotIn('<a ', (await domain.publication_values(self.db, item))['content'])

    async def test_source_identity_for_all_three_allowed_sources(self):
        for identity, url in [('zhaba', 'https://t.me/s/zhabqua/123'), ('vokrugtv', 'https://vokrug.tv/article/show/new-project/')]:
            item = original()
            item.update(source_id=identity)
            item['source']['url'] = url
            self.db = DB(item)
            saved = await self.save()
            source = (await domain.publication_values(self.db, saved))['sources']
            self.assertEqual(len(source), 1)
            self.assertEqual(source[0]['url'], domain.canonical_url(url))

    async def test_database_failure_returns_http_error_without_success(self):
        def fail(collection):
            raise RuntimeError('private storage diagnostic')
        self.db.editorial_imports.hook = fail
        await self.error(503, self.save())
        self.assertNotIn('telegram_draft', self.db.editorial_imports.rows[0])


@unittest.skipUnless(os.environ.get('SOURCE_IMPORT_INTEGRATION') == '1', 'SOURCE_IMPORT_INTEGRATION=1 uses a disposable MongoDB')
class TelegramMongoIntegration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        if API_STUB is not None:
            self.fail('Real backend dependencies are required for integration')
        from utils import database
        self.database = database
        self.name = 'humorpedia_telegram_test_' + uuid.uuid4().hex
        self.environment = patch.dict(os.environ, {'DB_NAME': self.name})
        self.environment.start()
        await database.close_db()
        self.db = await database.get_db()
        self.assertEqual(self.db.name, self.name)
        await self.db.news.create_index('slug', unique=True)
        self.imports = domain._imports()
        self.item = await self.enqueue()

    async def asyncTearDown(self):
        try:
            self.assertTrue(self.db.name.startswith('humorpedia_telegram_test_') and self.db.name == self.name)
            await self.db.client.drop_database(self.name)
            await self.database.close_db()
        finally:
            self.environment.stop()

    async def enqueue(self, body=None):
        parsed = {'kind': 'news', 'canonical_url': 'https://24smi.org/news/123-project.html',
                  'title': 'Оригинальный заголовок', 'body_html': body or original()['payload']['content'],
                  'excerpt': 'Исходный анонс', 'mentioned_names': []}
        return (await self.imports.enqueue_document(self.db, parsed, 'integration-editor', entities=([], [])))[0]

    async def test_second_confirmation_real_crud_structured_source_and_retry(self):
        saved = await domain.save_draft(self.db, self.item['_id'], 1, TITLE, BODY, 'telegram:test')
        saved = await domain.review_claims.claim(self.db, saved['_id'], saved['revision'], 'telegram:test')
        self.assertEqual(await self.db.news.count_documents({}), 0)
        self.assertEqual(await self.db.people.count_documents({}), 0)
        saved = await domain.revise(self.db, saved['_id'], saved['revision'], 'title', 'Уточнённый заголовок', 'telegram:test')
        self.assertEqual(await self.db.news.count_documents({}), 0)
        accepted = await domain.publish(self.db, saved['_id'], saved['revision'], 'telegram:test')
        again = await domain.publish(self.db, saved['_id'], saved['revision'], 'telegram:test')
        self.assertEqual(again['_id'], accepted['_id'])
        self.assertEqual(await self.db.news.count_documents({}), 1)
        news = await self.db.news.find_one({})
        self.assertEqual(news['status'], 'published')
        self.assertEqual(news['title'], 'Уточнённый заголовок')
        self.assertEqual(news['excerpt'], '')
        self.assertEqual(news['sources'], [{'title': '24СМИ', 'url': self.item['source']['url']}])
        self.assertEqual(domain._plain(news['content']), BODY)
        self.assertNotIn(self.item['source']['url'], news['content'])
        self.assertNotIn('telegram_original', news)
        self.assertEqual((await self.db.editorial_imports.find_one({'_id': self.item['_id']}))['telegram_original']['content'], self.item['payload']['content'])

    async def test_admin_edit_stale_revision_rejection_and_legacy_approval(self):
        from models.editorial_import import ImportEdit
        payload = deepcopy(self.item['payload'])
        payload['title'] = 'Правка админки'
        edited = await self.imports.edit_item(self.db, self.item['_id'], ImportEdit(revision=1, payload=payload), 'admin:test')
        with self.assertRaises(HTTPException) as exc:
            await domain.save_draft(self.db, self.item['_id'], 1, TITLE, BODY, 'telegram:test')
        self.assertEqual(exc.exception.status_code, 409)
        self.assertNotIn('telegram_draft', edited)
        # Existing non-Telegram approval retains its attribution-in-body contract.
        await self.imports.approve_item(self.db, edited['_id'], edited['revision'], 'admin:test')
        news = await self.db.news.find_one({})
        self.assertIn(self.item['source']['url'], news['content'])
        self.assertEqual(news['title'], 'Правка админки')

    async def test_refusal_and_reused_source_do_not_create_a_second_page(self):
        saved = await domain.save_draft(self.db, self.item['_id'], 1, TITLE, BODY, 'telegram:test')
        saved = await domain.review_claims.claim(self.db, saved['_id'], saved['revision'], 'telegram:test')
        await domain.reject(self.db, saved['_id'], saved['revision'], 'telegram:test')
        with self.assertRaises(HTTPException):
            await domain.publish(self.db, saved['_id'], saved['revision'], 'telegram:test')
        self.assertEqual(await self.db.news.count_documents({}), 0)
        await self.db.news.insert_one({'_id': str(uuid.uuid4()), 'slug': 'existing-news', 'status': 'published',
                                       'sources': [{'title': 'Источник', 'url': self.item['source']['url']}]})
        fresh = await self.enqueue('<p>Обновлённая исходная статья и дополнительные сведения организаторов.</p>')
        with self.assertRaises(HTTPException) as exc:
            await domain.save_draft(self.db, fresh['_id'], 1, TITLE, BODY, 'telegram:test')
        self.assertEqual(exc.exception.status_code, 409)
        self.assertEqual(await self.db.news.count_documents({}), 1)


if __name__ == '__main__':
    unittest.main()
