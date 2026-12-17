"""Структурированные источники новости без переписывания редакционного содержимого."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from models.content import NewsCreate, NewsUpdate
from models.news_source import NewsSource
from routes import content_news as routes
from services import crud
from services.news_sources import public_news_sources, render_news_sources
from utils.auth import require_editor_on_write


@pytest.mark.parametrize("url", ["https://example.org", "http://example.org/path?a=1&b=2#section", "HTTPS://Example.org/Path", "https://example.org:8443/a", "https://пример.рф/публикация"])
def test_absolute_http_sources_preserve_the_original_valid_url(url):
    source = NewsSource(title="Название", url=url)
    assert source.url == url
    assert NewsCreate(title="Новость", slug="news", sources=[source]).model_dump()["sources"][0]["url"] == url
    assert NewsUpdate(sources=[source]).model_dump(exclude_unset=True) == {"sources": [{"title": "Название", "url": url}]}


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,bad", "/local", "//example.org", "https:example.org", "https:///example.org", "https://", "https://example.org:99999/a", "https://user:password@example.org", "https://@example.org", "https://example.org/a b", "https://example.org/\\bad", "https://exa\nmple.org"])
def test_invalid_or_relative_sources_are_rejected(url):
    with pytest.raises(ValidationError): NewsSource(title="Название", url=url)
    with pytest.raises(ValidationError): NewsUpdate(sources=[{"title": "Название", "url": url}])


@pytest.mark.parametrize("title", ["", "   ", None])
def test_source_title_is_required(title):
    with pytest.raises(ValidationError): NewsSource(title=title, url="https://example.org")


class NewsCollection:
    def __init__(self, document): self.document = deepcopy(document); self.writes = []
    async def find_one(self, query): return deepcopy(self.document) if query == {"_id": self.document["_id"]} else None
    async def update_one(self, query, update):
        if query != {"_id": self.document["_id"]}: return SimpleNamespace(matched_count=0)
        self.writes.append(deepcopy(update))
        self.document.update(deepcopy(update["$set"]))
        return SimpleNamespace(matched_count=1)


def client(monkeypatch, collection=None, authorized=True):
    app = FastAPI(); app.include_router(routes.router, prefix="/api")
    if authorized: app.dependency_overrides[require_editor_on_write] = lambda: None
    if collection: monkeypatch.setattr(crud, "get_db", AsyncMock(return_value=SimpleNamespace(news=collection)))
    return TestClient(app)


def test_sources_can_be_created_read_changed_and_cleared_without_rewriting_legacy_fields(monkeypatch):
    original = {"_id": "news", "slug": "news", "title": "Старая новость", "status": "published", "content": '<p style="color:#f00">Старый HTML &amp; текст</p>',
                "modules": [{"id": "m", "visible": False, "type": "text_block", "data": {"content": '<font color="red">Старый модуль</font>'}, "legacy": True}],
                "created_at": "2020-01-01T00:00:00Z", "published_at": "2021-02-03T00:00:00Z", "updated_at": "2022-01-01T00:00:00Z"}
    collection = NewsCollection(original)
    api = client(monkeypatch, collection)
    source = {"title": "Официальный сайт", "url": "https://example.org/news?a=1&b=2"}
    assert api.put('/api/content/news/news', json={"sources": [source]}).status_code == 200
    assert collection.document["sources"] == [source]
    for key in ("content", "modules", "created_at", "published_at", "status"):
        assert collection.document[key] == original[key]
    assert collection.document["updated_at"] != original["updated_at"]
    assert set(collection.writes[0]["$set"]) == {"sources", "updated_at"}
    assert api.put('/api/content/news/news', json={"title": "Уточнённый заголовок"}).status_code == 200
    assert collection.document["sources"] == [source]
    assert api.put('/api/content/news/news', json={"sources": []}).status_code == 200
    assert collection.document["sources"] == []
    assert collection.document["content"] == original["content"] and collection.document["modules"] == original["modules"]
    assert collection.document["published_at"] == original["published_at"]
    writes = len(collection.writes)
    assert api.put('/api/content/news/news', json={"sources": [{"title": "Недопустимо", "url": "https:///example.org"}]}).status_code == 422
    assert len(collection.writes) == writes

    monkeypatch.setattr(routes, "get_by_id_or_slug", AsyncMock(return_value={**original, "sources": [source]}))
    monkeypatch.setattr(routes, "editor_can_view_archived", AsyncMock(return_value=False))
    assert api.get('/api/content/news/news?raw=true').json()["sources"] == [source]
    monkeypatch.setattr(routes, "get_by_id_or_slug", AsyncMock(return_value=deepcopy(original)))
    assert "sources" not in api.get('/api/content/news/news?raw=true').json()

    monkeypatch.setattr(routes, "check_slug_unique", AsyncMock())
    writer = AsyncMock(return_value={"id": "created"})
    monkeypatch.setattr(routes, "create_content", writer)
    response = api.post('/api/content/news', json={"title": "Новая новость", "slug": "created", "sources": [source]})
    assert response.status_code == 200
    assert writer.call_args.args[1].model_dump()["sources"] == [source]


def test_source_updates_remain_protected_before_body_validation(monkeypatch):
    api = client(monkeypatch, authorized=False)
    assert api.put('/api/content/news/news', json={"sources": "bad"}).status_code in (401, 403)
    assert api.post('/api/content/news', json={"sources": "bad"}).status_code in (401, 403)


def test_read_projection_removes_invalid_sources_but_does_not_limit_their_number():
    source = {"title": '<script>Название</script> & "кавычки"', "url": "https://example.org?a=1&b=2", "private_note": "SECRET"}
    valid = public_news_sources([source, {"title": "Плохая ссылка", "url": "javascript:alert(1)"}])
    assert valid == [{"title": source["title"], "url": source["url"]}]
    assert "SECRET" not in str(valid)
    assert len(NewsCreate(title="Новость", slug="news", sources=[valid[0]] * 30).sources) == 30


@pytest.mark.parametrize("count", [0, 1, 2])
def test_native_sources_follow_news_text_and_have_safe_quiet_disclosure(monkeypatch, count):
    from test_public_html import load
    from services.public_html import render_html_page
    sources = [{"title": f'Источник {index} <script>&"', "url": f"https://example.org/{index}?a=1&b=2"} for index in range(count)]
    document = {"_id": "news", "title": "Новость", "slug": "news", "status": "published", "content": "<p>Основной текст новости</p>", "modules": [], "sources": sources}
    page = asyncio.run(load(monkeypatch, document, "news"))
    html = render_html_page(page)
    if not count:
        assert 'class="hp-news-sources"' not in html
        return
    assert html.index("Основной текст новости") < html.index('class="hp-news-sources"')
    assert html.count('target="_blank" rel="noopener noreferrer"') == count
    assert '<script>' not in html and '&lt;script&gt;' in html
    if count == 1:
        assert '<div class="hp-news-sources">' in html and '>Источник</a>' in html
        assert 'aria-label="Источник: Источник 0' in html and '<details' not in html
    else:
        assert '<details class="hp-news-sources"><summary>Источники (2)</summary>' in html
        assert '<details class="hp-news-sources" open' not in html
    article = asyncio.run(load(monkeypatch, document, "articles"))
    assert 'class="hp-news-sources"' not in render_html_page(article)
