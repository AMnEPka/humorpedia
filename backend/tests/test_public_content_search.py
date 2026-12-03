"""Public search follows rendered text rather than arbitrary stored JSON."""
import asyncio
import re
from copy import deepcopy
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from routes import content_search
from services.public_search import visible_search_text


def values(value, path):
    if not path:
        if isinstance(value, list):
            return [part for item in value for part in values(item, [])]
        return [value]
    if isinstance(value, list):
        return [part for item in value for part in values(item, path)]
    return values(value.get(path[0]), path[1:]) if isinstance(value, dict) else [None]


def matches(document, query):
    for key, expected in query.items():
        if key == '$and':
            if not all(matches(document, part) for part in expected): return False
        elif key == '$or':
            if not any(matches(document, part) for part in expected): return False
        elif isinstance(expected, dict) and '$elemMatch' in expected:
            if not any(isinstance(item, dict) and matches(item, expected['$elemMatch'])
                       for item in document.get(key) or []): return False
        else:
            actual = values(document, key.split('.'))
            if isinstance(expected, dict):
                if '$ne' in expected and expected['$ne'] in actual: return False
                if '$in' in expected and not any(item in expected['$in'] for item in actual): return False
                if '$nin' in expected and any(item in expected['$nin'] for item in actual): return False
                if '$regex' in expected and not any(isinstance(item, str) and re.search(
                    expected['$regex'], item, re.I if 'i' in expected.get('$options', '') else 0
                ) for item in actual): return False
            elif expected not in actual:
                return False
    return True


class Cursor:
    def __init__(self, documents): self.documents = deepcopy(documents)
    def sort(self, key, direction=1):
        for field, order in reversed(key if isinstance(key, list) else [(key, direction)]):
            self.documents.sort(key=lambda item: str(item.get(field) or ''), reverse=order < 0)
        return self
    def skip(self, count): self.documents = self.documents[count:]; return self
    def limit(self, count): self.documents = self.documents[:count]; return self
    def batch_size(self, count): return self
    async def to_list(self, count):
        await asyncio.sleep(0)
        return deepcopy(self.documents[:count])
    def __aiter__(self): return self.iterate()
    async def iterate(self):
        for document in self.documents: yield deepcopy(document)


class Collection:
    def __init__(self, documents=()): self.documents = list(documents); self.queries = []
    def find(self, query, projection=None):
        self.queries.append(query)
        return Cursor([doc for doc in self.documents if matches(doc, query)])
    async def count_documents(self, query): return sum(matches(doc, query) for doc in self.documents)
    async def find_one(self, query, projection=None):
        return next((deepcopy(doc) for doc in self.documents if matches(doc, query)), None)


class Database(dict):
    def __getitem__(self, key): return super().get(key, Collection())
    def __getattr__(self, key): return self[key]


def client_for(monkeypatch, database):
    monkeypatch.setattr(content_search, 'get_db', AsyncMock(return_value=database))
    app = FastAPI()
    app.include_router(content_search.router, prefix='/api')
    return TestClient(app)


def text_module(text, **extra):
    return {'type': 'text_block', 'data': {'content': text}, **extra}


def test_search_text_keeps_visible_words_and_never_indexes_html_attributes_or_private_fields():
    document = {'title': 'Команда', 'seo': {'meta_description': 'секретseo'},
                'admin_note': 'секретadmin', 'old_urls': ['секретurl'], 'modules': [
        text_module('<p>Видимая <b>биография</b> &amp; история</p><a href="/секретhref">Ссылка</a>'),
        text_module('секретhidden', visible=False),
        text_module('<script>секретscript</script><style>секретstyle</style>'),
        {'type': 'unknown', 'data': {'content': 'секретunknown'}},
        {'type': 'quiz_questions', 'data': {'questions': [{'answer': 'секретanswer'}]}},
    ]}
    text = visible_search_text(document, 'team')
    assert 'видимая биография & история' in text.lower()
    assert 'секрет' not in text


def test_canonical_season_excludes_stored_module_archive_and_includes_public_notes():
    document = {'modules': [text_module('секретархив')], 'season_data': {
        'intro_html': '<p>Вступительный текст</p>', 'source_id': 'секретid',
        'stages': [{'name': 'Финал', 'games': [{'jury': ['Член жюри'], 'notes': 'Содержание игры'}]}],
    }}
    text = visible_search_text(document, 'kvn')
    assert 'Вступительный текст' in text and 'Содержание игры' in text and 'Член жюри' in text
    assert 'секрет' not in text


def test_person_preferred_html_does_not_index_obsolete_plain_text_and_table_archive():
    document = {'modules': [
        {'type': 'text', 'data': {'content_html': '<p>Актуальная биография</p>', 'content': 'секретстарый'}},
        {'type': 'table', 'data': {'headers': ['Участник'], 'rows': [['Видимая строка']],
                                  'content': '<p>секреттаблица</p>', 'columns': [{'label': 'секретстиль'}]}},
    ]}
    text = visible_search_text(document, 'person')
    assert 'Актуальная биография' in text and 'Видимая строка' in text
    assert 'секрет' not in text


def test_search_matches_visible_body_after_titles_and_preserves_drafts(monkeypatch):
    database = Database(teams=Collection([
        {'_id': 'body', 'slug': 'body', 'title': 'Другая команда', 'status': 'published',
         'modules': [text_module('<p>Чемпионская биография.</p>')], 'admin_note': 'не выдавать'},
        {'_id': 'title', 'slug': 'title', 'title': 'Биография', 'status': 'draft'},
        {'_id': 'hidden', 'slug': 'hidden', 'title': 'Скрытый текст', 'status': 'published',
         'modules': [text_module('биография', visible=False)]},
        {'_id': 'attribute', 'slug': 'attribute', 'title': 'Атрибут', 'status': 'published',
         'modules': [text_module('<a href="/биография">Нет совпадения</a>')]},
        {'_id': 'seo', 'slug': 'seo', 'title': 'SEO', 'status': 'published',
         'seo': {'meta_description': 'биография'}},
        {'_id': 'archived', 'slug': 'archived', 'title': 'Биография', 'status': 'archived'},
    ]))
    with client_for(monkeypatch, database) as client:
        response = client.get('/api/content/search', params={'q': 'биография', 'types': 'team'})
    assert response.status_code == 200
    items = response.json()['team']
    assert [item['_id'] for item in items] == ['title', 'body']
    assert items[1]['search_excerpt'] == 'Чемпионская биография.'
    assert items[1]['path'] == '/kvn/teams/body'
    assert 'modules' not in items[1] and 'admin_note' not in items[1]


def test_jury_full_visible_heading_and_historical_article_are_discoverable(monkeypatch):
    database = Database(kvn=Collection([
        {'_id': 'stats', 'slug': 'vl-jury', 'full_path': 'kvn/vl-kvn/vl-jury',
         'title': 'Статистика жюри', 'status': 'draft'},
        {'_id': 'article', 'slug': 'referee-vysshaya-liga', 'full_path': 'kvn/vl-kvn/referee-vysshaya-liga',
         'title': 'Члены жюри Высшей лиги', 'status': 'published'},
    ]))
    with client_for(monkeypatch, database) as client:
        found = client.get('/api/content/search', params={'q': 'жюри Высшей лиги'}).json()
        suggestions = client.get('/api/content/search/autocomplete', params={'q': 'жюри'}).json()
    assert {item['_id'] for item in found['kvn']} == {'stats', 'article'}
    assert any(item['path'] == '/kvn/vl-kvn/vl-jury' and 'Высшей лиги' in item['title']
               for item in suggestions)


def test_tags_are_literal_complete_and_paginate_with_stable_ties(monkeypatch):
    tag = 'Stand-Up против РЭПА (1/4) + [тег]'
    rows = [{'_id': str(index).zfill(2), 'slug': str(index), 'title': str(index),
             'status': 'draft', 'tags': [tag], 'created_at': '2026-12-03'} for index in range(5)]
    database = Database(cities=Collection(rows), kvn=Collection([
        {'_id': 'kvn', 'slug': 'vl-kvn', 'full_path': 'kvn/vl-kvn', 'title': 'Лига', 'tags': [tag]}]),
        shows=Collection([{'_id': 'show', 'slug': 'season', 'full_path': 'show/season',
                           'title': 'Сезон шоу', 'tags': [tag]}]))
    with client_for(monkeypatch, database) as client:
        response = client.get('/api/content/search/by-tag', params={'tag': tag, 'skip': 2, 'limit': 2})
    assert response.status_code == 200
    result = response.json()
    assert result['tag'] == tag and result['total'] == 7
    assert [item['_id'] for item in result['results']['city']['items']] == ['02', '03']
    assert result['results']['kvn'] == {'count': 1, 'items': []}
    assert result['results']['show'] == {'count': 1, 'items': []}
    with client_for(monkeypatch, database) as client:
        first = client.get('/api/content/search/by-tag', params={'tag': tag}).json()
    assert first['results']['show']['items'][0]['path'] == '/shows/show/season'


def test_native_tag_page_preserves_slash_and_uses_page_skip():
    from services.public_pages import load_public_path
    from urllib.parse import quote
    tag = 'Stand-Up против РЭПА (1/4)'
    database = Database(cities=Collection([
        {'_id': str(index).zfill(2), 'slug': str(index), 'title': 'Город ' + str(index),
         'status': 'published', 'tags': [tag]} for index in range(21)
    ]))
    page = asyncio.run(load_public_path(database, '/tags/' + tag, 'page=2', options={
        'site_origin': 'https://humorpedia.ru', 'indexing_enabled': True,
        'default_image_url': '/media/share.png',
    }))
    assert page.metadata.canonical_url == 'https://humorpedia.ru/tags/' + quote(tag, safe='') + '?page=2'
    assert ('Город 20', '/city/20') in page.links
    assert not any(label == 'Город 0' for label, path in page.links)
    assert any(label == 'Предыдущая страница' and '%2F' in path for label, path in page.links)


def test_inline_html_entities_visible_facts_and_history_are_searchable(monkeypatch):
    database = Database(teams=Collection([
        {'_id': 'html', 'slug': 'html', 'title': 'Первая',
         'modules': [text_module('<p><b>био</b>графия &#x447;&#x435;&#x43c;&#x43f;&#x438;&#x43e;&#x43d;&#x430;</p>')]},
        {'_id': 'facts', 'slug': 'facts', 'title': 'Вторая', 'facts': {'Достижение': 'Чемпион', 'Город': 'Томск'},
         'modules': [{'type': 'facts_table'}]},
        {'_id': 'hidden-facts', 'slug': 'hidden-facts', 'title': 'Третья', 'facts': {'Достижение': 'Чемпион'},
         'modules': [{'type': 'facts_table', 'visible': False}]},
        {'_id': 'history', 'slug': 'history', 'title': 'Четвёртая', 'history': '<p>Биография чемпиона</p>'},
    ]))
    with client_for(monkeypatch, database) as client:
        combined = client.get('/api/content/search', params={'q': 'биография чемпиона', 'types': 'team'}).json()
        facts = client.get('/api/content/search', params={'q': 'Чемпион', 'types': 'team'}).json()
    assert {item['_id'] for item in combined['team']} == {'html', 'history'}
    assert 'facts' in {item['_id'] for item in facts['team']}
    assert 'hidden-facts' not in {item['_id'] for item in facts['team']}


def test_exact_title_is_global_first_even_after_many_title_candidates(monkeypatch):
    teams = [{'_id': str(index), 'slug': 'team-' + str(index), 'title': 'КВН ' + str(index),
              'updated_at': '1'} for index in range(510)]
    database = Database(teams=Collection(teams), sections=Collection([
        {'_id': 'root', 'slug': 'kvn', 'full_path': 'kvn', 'title': 'КВН', 'updated_at': '1'}]))
    with client_for(monkeypatch, database) as client:
        result = client.get('/api/content/search', params={'q': 'КВН', 'limit': 3}).json()
    rows = [item for group in result.values() for item in group]
    assert min(rows, key=lambda item: item['search_rank'])['path'] == '/kvn'
    assert all(isinstance(item['search_rank'], int) for item in rows)


def test_body_phrase_precedes_scattered_words_and_later_exact_name(monkeypatch):
    database = Database(articles=Collection([
        {'_id': 'scattered', 'slug': 'scattered', 'title': 'А', 'modules': [text_module('биография длинная история чемпиона')]},
        {'_id': 'phrase', 'slug': 'phrase', 'title': 'Я', 'modules': [text_module('биография чемпиона')]},
    ]), news=Collection([{'_id': 'exact', 'slug': 'exact', 'title': 'Биография чемпиона'}]))
    with client_for(monkeypatch, database) as client:
        result = client.get('/api/content/search', params={'q': 'биография чемпиона'}).json()
    rows = sorted([item for group in result.values() for item in group], key=lambda item: item['search_rank'])
    assert [item['_id'] for item in rows] == ['exact', 'phrase', 'scattered']


def test_projection_reads_only_versions_when_warm_and_refreshes_update_delete_and_visibility():
    from services.public_search import load_search_projection
    collection = Collection([{'_id': 'one', 'slug': 'one', 'title': 'Одна', 'updated_at': '1',
                              'modules': [text_module('Первый текст')]}])
    database = Database(teams=collection)

    async def scenario():
        first = await load_search_projection(database, 'teams', 'team')
        assert 'Первый текст' in first[0][1]
        assert len(collection.queries) == 2
        await load_search_projection(database, 'teams', 'team')
        assert len(collection.queries) == 3
        collection.documents[0].update(updated_at='2', modules=[text_module('Второй текст')])
        updated = await load_search_projection(database, 'teams', 'team')
        assert 'Второй текст' in updated[0][1] and 'Первый текст' not in updated[0][1]
        collection.documents[0].update(updated_at='3', status='archived')
        assert await load_search_projection(database, 'teams', 'team') == ()
        collection.documents[0].update(updated_at='4', status='published')
        assert len(await load_search_projection(database, 'teams', 'team')) == 1
        collection.documents.clear()
        assert await load_search_projection(database, 'teams', 'team') == ()
    asyncio.run(scenario())


def test_parallel_cold_projection_is_built_once_and_temporary_databases_are_released():
    import gc
    import weakref
    from services.public_search import load_search_projection, _PROJECTIONS
    database = Database(teams=Collection([{'_id': 'one', 'slug': 'one', 'title': 'Одна', 'updated_at': '1'}]))
    reference = weakref.ref(database)
    database_id = id(database)

    async def scenario():
        first, second = await asyncio.gather(*(
            load_search_projection(database, 'teams', 'team') for _ in range(2)
        ))
        assert first == second and len(first) == 1
        assert sum('_id' in query for query in database.teams.queries) == 1
    asyncio.run(scenario())
    del database
    gc.collect()
    assert reference() is None
    assert not any(key[0] == database_id for key in _PROJECTIONS)


def test_unversioned_documents_refresh_and_bson_identifiers_are_json_safe(monkeypatch):
    from bson import ObjectId
    object_id = ObjectId()
    database = Database(teams=Collection([
        {'_id': object_id, 'slug': 'team', 'title': 'Команда', 'tags': ['тег'],
         'modules': [text_module('Первая биография')]},
    ]))
    with client_for(monkeypatch, database) as client:
        first = client.get('/api/content/search', params={'q': 'биография', 'types': 'team'})
        assert first.status_code == 200 and first.json()['team'][0]['_id'] == str(object_id)
        database.teams.documents[0]['modules'] = [text_module('Другой текст')]
        assert client.get('/api/content/search', params={'q': 'биография', 'types': 'team'}).json() == {}
        tags = client.get('/api/content/search/by-tag/тег')
        assert tags.status_code == 200 and tags.json()['results']['team']['items'][0]['_id'] == str(object_id)


def test_jury_search_aliases_rank_current_statistics_above_a_single_year(monkeypatch):
    database = Database(kvn=Collection([
        {'_id': 'stats', 'slug': 'vl-jury', 'full_path': 'kvn/vl-kvn/vl-jury',
         'title': 'Статистика жюри', 'updated_at': '1'},
        {'_id': 'year', 'slug': 'jury-2022', 'full_path': 'kvn/vl-kvn/2022/jury-2022',
         'title': 'Жюри Высшей лиги 2022', 'updated_at': '1'},
    ]))
    with client_for(monkeypatch, database) as client:
        result = client.get('/api/content/search', params={'q': 'жюри Высшей лиги'}).json()['kvn']
        suggestions = client.get('/api/content/search/autocomplete', params={'q': 'жюри вышки'}).json()
    assert min(result, key=lambda item: item['search_rank'])['_id'] == 'stats'
    assert [item['path'] for item in suggestions] == ['/kvn/vl-kvn/vl-jury']
