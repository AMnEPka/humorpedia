"""Service-page readers keep editorial sources out of public article features."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

from starlette.requests import Request
from fastapi import FastAPI, HTTPException
import httpx

from tests.test_public_pages import Collection, Database, OPTIONS, matches


def test_support_api_does_not_increment_article_views_and_returns_only_page_fields(monkeypatch):
    from routes import content_articles
    article = {'_id': 'source', 'slug': 'support', 'title': 'Поддержать проект', 'status': 'published',
               'modules': [{'type': 'text_block', 'data': {'content': '<p>Авторский текст</p>'}}],
               'rating': {'average': 5}, 'views': 42, 'author_name': 'Автор'}
    before = deepcopy(article)
    read = AsyncMock(return_value=article)
    monkeypatch.setattr(content_articles, 'get_by_id_or_slug', read)
    monkeypatch.setattr(content_articles.LinkResolver, 'resolve_document', AsyncMock())
    monkeypatch.setattr(content_articles, 'decorate_document', AsyncMock())
    request = Request({'type': 'http', 'app': SimpleNamespace(state=SimpleNamespace(html_page_metadata=OPTIONS))})
    result = asyncio.run(content_articles.get_support_page(request, include_page_metadata=True))
    read.assert_awaited_once_with('articles', 'support', 'Page not found', increment_views=False, editor=False)
    assert set(result) == {'title', 'modules', 'page_metadata'}
    assert result['modules'] == article['modules']
    assert result['page_metadata']['canonical_url'] == 'https://humorpedia.ru/support'
    assert result['page_metadata']['og_type'] == 'website'
    assert article == before


def test_public_catalog_hides_support_but_editor_can_still_find_the_source(monkeypatch):
    from routes import content_articles
    read = AsyncMock(return_value={'items': []})
    monkeypatch.setattr(content_articles, 'list_content', read)
    editor = AsyncMock(return_value=False)
    monkeypatch.setattr(content_articles, 'editor_can_view_archived', editor)
    for is_editor in (False, True):
        editor.return_value = is_editor
        asyncio.run(content_articles.list_articles(skip=0, limit=20, sort='-created_at', request=None))
        query = read.call_args.args[3]
        assert matches({'slug': 'support'}, query) is is_editor
        assert matches({'slug': 'editorial-article'}, query)


def test_manual_homepage_selection_never_reintroduces_support():
    from services.homepage import public_homepage
    from models.homepage import HomepageSettings
    settings = HomepageSettings().model_dump()
    settings['articles'].update({'mode': 'manual', 'ids': ['support', 'article']})
    db = Database(site_settings=Collection([{'_id': 'homepage',
        **settings}]),
        articles=Collection([
            {'_id': 'support', 'slug': 'support', 'status': 'published'},
            {'_id': 'article', 'slug': 'other', 'status': 'published'},
        ]))
    result = asyncio.run(public_homepage(db))
    assert [item['_id'] for item in result['articles']['items']] == ['article']


def test_support_cannot_be_an_automatic_manual_or_pinned_recommendation():
    from services.recommendations import public_item, _candidate_query
    support = {'_id': 'support', 'slug': 'support', 'title': 'Поддержать проект', 'status': 'published'}
    assert not matches(support, _candidate_query('article'))
    assert public_item(support, 'article') is None
    assert public_item(support, 'article', manual=True) is None


def test_removed_about_links_are_unwrapped_without_mutating_stored_text():
    from services.link_resolver import resolve_targets, replace_links
    raw = '<p>Текст <a href="/about#top">о проекте</a>, <a href="/articles/support">поддержать</a>.</p>'
    db = Database(articles=Collection([{'_id': 'support', 'slug': 'support', 'status': 'published'}]))
    targets = asyncio.run(resolve_targets(db, {'about', 'articles/support'}))
    assert targets == {'about': None, 'articles/support': '/support'}
    assert replace_links(raw, targets) == '<p>Текст о проекте, <a href="/support">поддержать</a>.</p>'


def test_real_article_detail_handler_redirects_html_support_alias_without_a_chain(monkeypatch, tmp_path):
    from routes import public_html as routes
    from services import public_html_dispatch as dispatch
    from services import foreign_agent_notices
    from services.public_html import load_html_page
    from tests.test_public_html_routes import config
    source = {'_id': 'support', 'slug': 'support', 'title': 'Поддержать проект', 'status': 'published',
              'old_urls': ['/support.html'], 'content': '<p>Авторский текст</p>'}
    database = Database(articles=Collection([source]))

    async def load(kind, slug, **options):
        if slug != 'support':
            raise HTTPException(404)
        return await load_html_page(kind, slug, document=source, database=database, **options)

    monkeypatch.setattr(routes, 'load_html_page', load)
    monkeypatch.setattr(dispatch, 'load_html_page', load)
    monkeypatch.setattr(routes, 'get_db', AsyncMock(return_value=database))
    monkeypatch.setattr(dispatch, 'get_db', AsyncMock(return_value=database))
    monkeypatch.setattr(foreign_agent_notices, 'get_db', AsyncMock(return_value=database))
    app = FastAPI()
    routes.register_public_html(app, config(tmp_path))

    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://test',
                                     headers={'X-Humorpedia-Release': app.state.public_html_release.release_id}) as client:
            for alias in ('/articles/support', '/articles/support.html', '/support.html'):
                for method in ('GET', 'HEAD'):
                    response = await client.request(method, alias)
                    assert response.status_code == 301
                    assert response.headers['location'] == 'https://humorpedia.ru/support'
            page = await client.get('/support')
            assert page.status_code == 200 and 'Авторский текст' in page.text
            assert '<meta property="og:type" content="website">' in page.text
            assert (await client.get('/about')).status_code == 404
    asyncio.run(check())
