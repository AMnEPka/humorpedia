"""Public search follows rendered text rather than arbitrary stored JSON."""
import asyncio
import re
from copy import deepcopy
from unittest.mock import AsyncMock

import pytest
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


def test_support_is_a_service_search_result_instead_of_an_article(monkeypatch):
    database = Database(articles=Collection([
        {'_id': 'support-source', 'slug': 'support', 'status': 'published', 'title': 'Поддержать проект',
         'modules': [{'type': 'text_block', 'data': {'content': 'Авторский текст поддержки'}}]},
        {'_id': 'article', 'slug': 'project', 'status': 'published', 'title': 'Проект на сцене'},
    ]))
    with client_for(monkeypatch, database) as client:
        data = client.get('/api/content/search', params={'q': 'проект'}).json()
        assert data['page'][0]['path'] == '/support'
        assert data['page'][0]['title'] == 'Поддержать проект'
        assert all(item['_id'] != 'support-source' for items in data.values() if isinstance(items, list) for item in items)
        assert all(item['path'] != '/support' for item in client.get('/api/content/search', params={'q': 'проект', 'types': 'article'}).json()['article'])
        suggestions = client.get('/api/content/search/autocomplete', params={'q': 'поддержать'}).json()
        assert len(suggestions) == 1
        assert suggestions[0]['type'] == 'page' and suggestions[0]['path'] == '/support'


def text_module(text, **extra):
    return {'type': 'text_block', 'data': {'content': text}, **extra}


def test_body_hits_have_a_separate_group_and_autocomplete_type_without_title_duplicates(monkeypatch):
    database = Database(shows=Collection([
        {'_id': 'show-title', 'slug': 'named', 'title': 'Биография',
         'modules': [text_module('Биография в тексте')]},
        {'_id': 'show-body', 'slug': 'season', 'full_path': 'project/season', 'title': 'Сезон проекта',
         'modules': [text_module('<p>Здесь биография гостя.</p>')]},
        {'_id': 'show-alias', 'slug': 'alias', 'title': 'Псевдоним', 'aliases': ['Биография гостя'],
         'modules': [text_module('Биография в тексте')]},
    ]))
    with client_for(monkeypatch, database) as client:
        found = client.get('/api/content/search', params={'q': 'биография'}).json()
        hints = client.get('/api/content/search/autocomplete', params={'q': 'биография'}).json()
    assert [item['_id'] for item in found['show']] == ['show-title', 'show-alias']
    assert [item['_id'] for item in found['content']] == ['show-body']
    body = found['content'][0]
    assert body['source_type'] == 'show' and body['path'] == '/shows/project/season'
    assert body['search_excerpt'] == 'Здесь биография гостя.'
    assert {item['id']: item['type'] for item in hints} == {
        'show-title': 'show', 'show-alias': 'show', 'show-body': 'content',
    }
    hint = next(item for item in hints if item['type'] == 'content')
    assert hint['source_type'] == 'show' and hint['path'] == body['path']
    assert hint['search_excerpt'] == hint['context'] == body['search_excerpt']
    assert hints[-1]['type'] == 'content'


def test_content_filter_has_its_own_quota_and_excludes_all_named_matches(monkeypatch):
    database = Database(people=Collection([
        *[{'_id': str(index), 'slug': 'name-' + str(index), 'title': 'Биография ' + str(index),
           'modules': [text_module('Биография и в тексте')]} for index in range(5)],
        {'_id': 'body', 'slug': 'body', 'title': 'Гость', 'modules': [text_module('Биография гостя')]},
    ]))
    with client_for(monkeypatch, database) as client:
        all_results = client.get('/api/content/search', params={'q': 'биография', 'limit': 1}).json()
        body = client.get('/api/content/search', params={'q': 'биография', 'types': 'content', 'limit': 1}).json()
        names = client.get('/api/content/search', params={'q': 'биография', 'types': 'person', 'limit': 1}).json()
        hint = client.get('/api/content/search/autocomplete', params={'q': 'биография', 'limit': 1}).json()
    assert len(all_results['person']) == 1
    assert body.keys() == {'content'} and [item['_id'] for item in body['content']] == ['body']
    assert names.keys() == {'person'} and len(names['person']) == 1
    assert len(hint) == 1 and hint[0]['type'] == 'person'


def test_excluded_public_families_never_leak_from_names_or_body_or_explicit_types(monkeypatch):
    rows = [{'_id': 'name', 'slug': 'name', 'full_path': 'name', 'title': 'Биография'},
            {'_id': 'body', 'slug': 'body', 'full_path': 'body', 'title': 'Другое',
             'modules': [text_module('Биография гостя')]}]
    database = Database({kind: Collection(rows) for kind in ('sections', 'cities', 'quizzes', 'wiki')})
    with client_for(monkeypatch, database) as client:
        for types in (None, 'content', 'section,city,quiz,wiki,content'):
            params = {'q': 'биография', **({'types': types} if types else {})}
            assert client.get('/api/content/search', params=params).json() == {}
        assert client.get('/api/content/search/autocomplete', params={'q': 'биография'}).json() == []
    assert not any(collection.queries for collection in database.values())


def test_content_results_keep_source_identity_and_allow_heading_words_when_body_is_needed(monkeypatch):
    database = Database(people=Collection([
        {'_id': 'same', 'slug': 'one', 'title': 'Другой человек', 'modules': [text_module('Биография чемпиона')]},
        {'_id': 'heading', 'slug': 'heading', 'title': 'Биография', 'modules': [text_module('Чемпиона')]},
        {'_id': 'only-heading', 'slug': 'only-heading', 'title': 'Биография известного чемпиона',
         'modules': [text_module('Совсем другой текст')]},
    ]), articles=Collection([
        {'_id': 'same', 'slug': 'two', 'title': 'Другая статья', 'modules': [text_module('Биография чемпиона')]},
    ]))
    with client_for(monkeypatch, database) as client:
        found = client.get('/api/content/search', params={'q': 'биография чемпиона', 'types': 'content'}).json()
    assert {(item['source_type'], item['_id']) for item in found['content']} == {
        ('person', 'same'), ('article', 'same'), ('person', 'heading'),
    }
    assert next(item for item in found['content'] if item['_id'] == 'heading')['search_excerpt'] == 'Чемпиона'


def test_relationship_results_and_literal_content_are_both_discoverable_with_empty_or_full_relations(monkeypatch):
    database = Database(teams=Collection([{'_id': 'team', 'slug': 'prima', 'title': 'Прима'}]),
        people=Collection([{'_id': 'captain', 'slug': 'captain', 'title': 'Капитан',
                            'modules': [text_module('Капитан Примы рассказал о команде.')]}]),
        memberships=Collection([{'team_id': 'team', 'person_id': 'captain', 'roles': ['капитан']}]),
        articles=Collection([{'_id': 'body', 'slug': 'body', 'title': 'История команды',
                             'modules': [text_module('Капитан Примы пришёл на встречу.')]},
                            {'_id': 'empty-relation', 'slug': 'empty-relation', 'title': 'Другая история',
                             'modules': [text_module('Капитан неизвестной команды пришёл на встречу.')]},
        ]))
    with client_for(monkeypatch, database) as client:
        found = client.get('/api/content/search', params={'q': 'капитан Примы', 'include_content_total': True}).json()
        content_only = client.get('/api/content/search', params={
            'q': 'капитан Примы', 'types': 'content', 'include_content_total': True}).json()
        hints = client.get('/api/content/search/autocomplete', params={'q': 'капитан Примы'}).json()
        empty = client.get('/api/content/search', params={'q': 'капитан неизвестной команды'}).json()
        empty_hints = client.get('/api/content/search/autocomplete', params={'q': 'капитан неизвестной команды'}).json()
    assert found['person'][0]['_id'] == 'captain'
    assert found['content'][0]['_id'] == 'body'
    assert [(item['source_type'], item['path']) for item in found['content']] == [
        (item['source_type'], item['path']) for item in content_only['content']]
    assert found['content_total'] == content_only['content_total'] == 1
    assert [item['type'] for item in hints] == ['person', 'content']
    assert empty.keys() == {'content'} and empty['content'][0]['_id'] == 'empty-relation'
    assert [item['type'] for item in empty_hints] == ['content']


@pytest.mark.parametrize('named_count', [7, 2, 0])
def test_autocomplete_fills_only_free_slots_with_body_hits_and_keeps_full_content_count(monkeypatch, named_count):
    database = Database(people=Collection([
        {'_id': 'name-' + str(index), 'slug': 'name-' + str(index),
         'title': 'Мокеева' + (' ' + str(index) if index else '')} for index in range(named_count)
    ]), shows=Collection([
        {'_id': 'body-' + str(index), 'slug': 'body-' + str(index), 'title': 'Шоу ' + str(index),
         'modules': [text_module('Начало длинного текста. ' * 30 + 'Мокеева участвовала в шоу.')]} for index in range(7)
    ]))
    with client_for(monkeypatch, database) as client:
        hints = client.get('/api/content/search/autocomplete', params={'q': 'Мокеева', 'limit': 5}).json()
        single = client.get('/api/content/search/autocomplete', params={'q': 'Мокеева', 'limit': 1}).json()
        found = client.get('/api/content/search', params={
            'q': 'Мокеева', 'limit': 100, 'include_content_total': True}).json()
    direct_slots = min(named_count, 5)
    assert [item['type'] for item in hints] == ['person'] * direct_slots + ['content'] * (5 - direct_slots)
    assert single[0]['type'] == ('person' if named_count else 'content')
    if named_count:
        assert hints[0]['id'] == single[0]['id'] == 'name-0'
    body_hints = [item for item in hints if item['type'] == 'content']
    assert [item['id'] for item in body_hints] == ['body-' + str(index) for index in range(5 - direct_slots)]
    assert all('Мокеева' in item['search_excerpt'] for item in body_hints)
    assert found['content_total'] == len(found['content']) == 7


def test_autocomplete_preserves_visible_team_city_but_never_hidden_facts(monkeypatch):
    database = Database(teams=Collection([
        {'_id': 'visible', 'slug': 'visible', 'title': 'Союз', 'facts': {'Город': 'Тюмень'},
         'modules': [{'type': 'facts_table'}]},
        {'_id': 'hidden', 'slug': 'hidden', 'title': 'Союз скрытый', 'facts': {'Город': 'Секретный город'},
         'modules': [{'type': 'facts_table', 'visible': False}]},
    ]))
    with client_for(monkeypatch, database) as client:
        hints = client.get('/api/content/search/autocomplete', params={'q': 'союз'}).json()
    assert {item['id']: item['context'] for item in hints} == {'visible': 'Тюмень', 'hidden': 'КВН'}


def test_content_pagination_is_stable_across_families_and_reports_the_exact_total(monkeypatch):
    database = Database(people=Collection([
        {'_id': 'name', 'slug': 'name', 'title': 'Биография', 'modules': [text_module('Биография')]},
        *[{'_id': str(index), 'slug': str(index), 'title': 'Одинаковый заголовок',
           'modules': [text_module('Биография гостя')]} for index in range(3)],
    ]), shows=Collection([
        {'_id': str(index), 'slug': str(index), 'title': 'Одинаковый заголовок',
         'modules': [text_module('Биография гостя')]} for index in range(3)
    ]))
    with client_for(monkeypatch, database) as client:
        params = {'q': 'биография', 'types': 'content', 'limit': 2, 'include_content_total': True}
        pages = [client.get('/api/content/search', params={**params, 'content_offset': offset}).json()
                 for offset in (0, 2, 4, 6)]
        plain = client.get('/api/content/search', params={'q': 'биография', 'types': 'content', 'limit': 2}).json()
        invalid = client.get('/api/content/search', params={**params, 'content_offset': -1})
    assert all(page['content_total'] == 6 for page in pages)
    rows = [(item['source_type'], item['_id']) for page in pages for item in page.get('content', [])]
    assert rows == [('person', str(index)) for index in range(3)] + [('show', str(index)) for index in range(3)]
    assert pages[-1] == {'content_total': 6} and invalid.status_code == 422
    assert 'content_total' not in plain and plain['content'] == pages[0]['content']


def test_native_content_pagination_retains_query_and_forwards_the_offset(monkeypatch):
    from services import public_pages
    reader = AsyncMock(return_value={'content_total': 205, 'content': [
        {'_id': 'one', 'slug': 'one', 'title': 'Статья', 'source_type': 'article', 'search_excerpt': 'Биография гостя'},
    ]})
    monkeypatch.setattr(public_pages, 'invoke_public_read', reader)
    page = asyncio.run(public_pages.load_public_path(Database(), '/search', 'q=биография&type=content&page=2', options={
        'site_origin': 'https://humorpedia.ru', 'indexing_enabled': True, 'default_image_url': '/media/share.png',
    }))
    assert reader.await_args.kwargs['content_offset'] == 100
    assert reader.await_args.kwargs['include_content_total'] is True
    assert any(label == 'Следующая страница' and 'page=3' in path and 'type=content' in path and 'q=' in path
               for label, path in page.links)
    assert any(label == 'Предыдущая страница' and 'page=' not in path and 'type=content' in path
               for label, path in page.links)
    assert page.blocks[0].body_text == 'Найдено материалов: 205'


def test_native_search_content_filter_keeps_canonical_source_and_excerpt_and_filter_navigation(monkeypatch):
    from services import public_pages
    from services.public_html import render_html_page
    reader = AsyncMock(return_value={'content': [
        {'_id': 'one', 'slug': 'season', 'full_path': 'project/season', 'title': 'Сезон шоу',
         'source_type': 'show', 'path': '/shows/project/season', 'search_excerpt': 'Текст о Дорохове'},
    ]})
    monkeypatch.setattr(public_pages, 'invoke_public_read', reader)
    page = asyncio.run(public_pages.load_public_path(Database(), '/search', 'q=Дорохов&type=content', options={
        'site_origin': 'https://humorpedia.ru', 'indexing_enabled': True, 'default_image_url': '/media/share.png',
    }))
    assert reader.await_args.kwargs['types'] == 'content'
    assert any('/shows/project/season' == path and 'Сезон шоу' in label for label, path in page.links)
    rendered = render_html_page(page)
    assert 'Текст о Дорохове' in rendered and 'Содержимое' in rendered
    assert any('type=content' in path and 'q=' in path for label, path in page.links if label == 'Содержимое')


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
        response = client.get('/api/content/search', params={'q': 'биография'})
    assert response.status_code == 200
    items = response.json()['team']
    assert [item['_id'] for item in items] == ['title']
    body = response.json()['content'][0]
    assert body['_id'] == 'body' and body['source_type'] == 'team'
    assert body['search_excerpt'] == 'Чемпионская биография.'
    assert body['path'] == '/kvn/teams/body'
    assert 'modules' not in body and 'admin_note' not in body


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
        combined = client.get('/api/content/search', params={'q': 'биография чемпиона', 'types': 'content'}).json()
        facts = client.get('/api/content/search', params={'q': 'Чемпион', 'types': 'content'}).json()
    assert {item['_id'] for item in combined['content']} == {'html', 'history'}
    assert 'facts' in {item['_id'] for item in facts['content']}
    assert 'hidden-facts' not in {item['_id'] for item in facts['content']}


def test_exact_title_is_global_first_even_after_many_title_candidates(monkeypatch):
    teams = [{'_id': str(index), 'slug': 'team-' + str(index), 'title': 'КВН ' + str(index),
              'updated_at': '1'} for index in range(510)]
    database = Database(teams=Collection(teams), kvn=Collection([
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
        first = client.get('/api/content/search', params={'q': 'биография', 'types': 'content'})
        assert first.status_code == 200 and first.json()['content'][0]['_id'] == str(object_id)
        database.teams.documents[0]['modules'] = [text_module('Другой текст')]
        assert client.get('/api/content/search', params={'q': 'биография', 'types': 'content'}).json() == {}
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
