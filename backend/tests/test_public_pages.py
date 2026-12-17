"""Public route identity, visibility and projection without writers or a database."""
import asyncio
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

OPTIONS = dict(site_origin="https://humorpedia.ru", indexing_enabled=True, default_image_url="/media/share.png")


def matches(document, query):
    for key, value in query.items():
        if key == "$and":
            if not all(matches(document, condition) for condition in value): return False
        elif key == "$or":
            if not any(matches(document, condition) for condition in value): return False
        elif isinstance(value, dict) and "$in" in value:
            if document.get(key) not in value["$in"]: return False
        elif isinstance(value, dict) and "$ne" in value:
            if document.get(key) == value["$ne"]: return False
        elif isinstance(document.get(key), list):
            if value not in document[key]: return False
        elif document.get(key) != value:
            return False
    return True


class Cursor:
    def __init__(self, documents): self.documents = deepcopy(documents)
    def sort(self, *args): return self
    def skip(self, count): self.documents = self.documents[count:]; return self
    def limit(self, count): self.documents = self.documents[:count]; return self
    def batch_size(self, count): return self
    async def to_list(self, count): return deepcopy(self.documents if count is None else self.documents[:count])
    def __aiter__(self): return self.iterate()
    async def iterate(self):
        for document in self.documents: yield document


class Collection:
    def __init__(self, documents=()): self.documents = list(documents)
    async def find_one(self, query, *args, **kwargs):
        return next((deepcopy(doc) for doc in self.documents if matches(doc, query)), None)
    def find(self, query, *args): return Cursor([doc for doc in self.documents if matches(doc, query)])
    async def count_documents(self, query): return sum(matches(doc, query) for doc in self.documents)
    async def aggregate(self, pipeline, **kwargs): return Cursor([])
    async def distinct(self, key, query=None): return []


class Database(dict):
    def __getitem__(self, key): return super().get(key, Collection())
    def __getattr__(self, key): return self[key]


def test_homepage_manual_settings_are_ordered_and_hide_unpublished_items():
    from services.homepage import public_homepage
    from services.public_pages import load_public_path
    db = Database(
        site_settings=Collection([{"_id": "homepage", "title": "Редакторская главная",
            "links": [{"label": "О проекте", "path": "/about"}], "random_enabled": False,
            "articles": {"title": "Выбор редакции", "more_label": "Каталог статей", "mode": "manual", "ids": ["b", "draft", "a"]},
            "news": {"title": "Новости", "more_label": "Все новости", "enabled": False}}]),
        articles=Collection([{"_id": "a", "slug": "one", "title": "Первая", "status": "published"},
                             {"_id": "b", "slug": "two", "title": "Вторая", "status": "published"},
                             {"_id": "draft", "slug": "draft", "title": "Скрыта", "status": "draft"}]),
    )
    payload = asyncio.run(public_homepage(db))
    assert "ids" not in payload["articles"]
    assert [item["_id"] for item in payload["articles"]["items"]] == ["b", "a"]
    page = asyncio.run(load_public_path(db, "/", options=OPTIONS))
    assert page.heading == "Редакторская главная"
    assert [block.heading for block in page.blocks if block.heading] == ["Выбор редакции", "Вторая", "Первая"]
    assert not any('/about' in (block.body_html or '') for block in page.blocks)


def test_home_first_render_uses_public_feed_cards_and_safe_bootstrap(monkeypatch):
    from services import public_pages
    from services.html_react_shell import render_react_shell
    from test_html_react_shell import TEMPLATE
    settings = {
        "title": "Главная", "links": [{"label": "Люди", "path": "/people"}],
        "random_enabled": False, "cards": [],
        "news": {"enabled": True, "mode": "auto", "title": "Новости", "more_label": "Все новости"},
        "articles": {"enabled": True, "mode": "auto", "title": "Статьи", "more_label": "Все статьи"},
    }
    reads = []
    async def feed(db, kind, **parameters):
        reads.append((kind, parameters["limit"]))
        if kind == "news":
            return {"items": [{"slug": "fresh", "title": "Новость", "important": True,
                                "published_at": "2026-12-07T22:30:00Z", "status": "published"}]}
        return {"items": [
            {"slug": "empty", "title": "Без фото", "status": "published"},
            {"slug": "cover", "title": "Статья </script><script>bad()</script>", "status": "published",
             "cover_image": {"url": "/images/cover.jpg"}, "excerpt": "Описание", "private_note": "SECRET"},
            {"slug": "hidden", "title": "SECRET", "status": "draft"},
        ]}
    monkeypatch.setattr(public_pages, "public_homepage", AsyncMock(return_value=settings))
    monkeypatch.setattr(public_pages, "invoke_public_read", feed)
    page = asyncio.run(public_pages.static_page(Database(), "/", "", options=OPTIONS))
    rendered = render_react_shell(page, TEMPLATE)
    assert reads == [("news", 10), ("articles", 6)]
    assert '<link rel="preload" href="/design-p4/MedeoSansVariable.woff2" as="font" type="font/woff2" crossorigin>' in rendered.split('</head>', 1)[0]
    assert 'class="hp-p4-home-grid"' in rendered
    assert 'class="hp-p4-global-nav"' in rendered
    assert 'class="hp-p4-theme' in rendered
    assert 'hp-p4-home-cover">' in rendered
    assert 'src="/images/cover.jpg"' in rendered
    assert '<time datetime="2026-12-07T22:30:00Z">08.12.2026</time>' in rendered
    assert 'aria-label="Важная новость"' in rendered
    assert rendered.index('href="/articles/cover"') < rendered.index('href="/articles/empty"')
    assert 'id="hp-home-data" type="application/json"' in rendered
    assert '<script>bad()' not in rendered and "SECRET" not in rendered


@pytest.mark.parametrize("fields,count,label", [
    ({}, 0, "Квиз"), ({"questions_count": None}, 0, "Квиз"),
    ({"questions_count": "неизвестно"}, 0, "Квиз"), ({"questions_count": float("inf")}, 0, "Квиз"),
    ({"questions_count": float("nan")}, 0, "Квиз"), ({"questions_count": -2}, 0, "Квиз"),
    ({"questions_count": 2.5}, 0, "Квиз"), ({"questions_count": "2.5"}, 0, "Квиз"),
    ({"questions_count": True}, 0, "Квиз"), ({"questions_count": []}, 0, "Квиз"),
    ({"questions_count": 2}, 2, "Квиз · 2 вопроса"), ({"questions_count": 2.0}, 2, "Квиз · 2 вопроса"),
    ({"questions_count": "5"}, 5, "Квиз · 5 вопросов"), ({"questions_count": " 5 "}, 5, "Квиз · 5 вопросов"),
])
def test_home_quiz_legacy_question_count_cannot_break_the_document(fields, count, label):
    from services.public_home import _card, render_home

    item = _card({"slug": "old-quiz", "title": "Архивный квиз", **fields})
    assert type(item.get("questions_count", 0)) is int
    assert item.get("questions_count", 0) == count
    data = {
        "settings": {"title": "Главная", "links": [], "news": {"enabled": False},
                     "articles": {"enabled": False}, "random_enabled": True, "random_title": "Наугад",
                     "cards": [{"kind": "quiz", "enabled": True}]},
        "news": [], "articles": [], "poll": None,
        "random": [["quiz", item]],
    }
    restored = json.loads(json.dumps(data, ensure_ascii=False, allow_nan=False))
    html = render_home(restored)
    assert html == render_home(data)
    assert f'<small>{label}</small>' in html
    assert '<h3>Архивный квиз</h3>' in html


@pytest.mark.parametrize("important", [True, False])
def test_homepage_native_news_heading_and_link_keep_the_importance_mark(monkeypatch, important):
    from services import public_pages
    from services.public_html import render_html_page

    document = {"_id": "news", "slug": "marked", "title": "Заметная новость", "status": "published", "important": important}
    monkeypatch.setattr(public_pages, "public_homepage", AsyncMock(return_value={
        "title": "Главная", "links": [], "random_enabled": False,
        "news": {"enabled": True, "mode": "manual", "items": [document], "title": "Новости", "more_label": "Все новости"},
        "articles": {"enabled": False},
    }))

    page = asyncio.run(public_pages.static_page(Database(), "/", "", options=OPTIONS))
    label = "🔥\u00a0Заметная новость" if important else "Заметная новость"
    assert (label, "/news/marked") in page.links
    assert f"<h2>{label}</h2>" in render_html_page(page)


def test_public_redirect_lookup_hides_archived_destinations(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routes import redirects
    from services.cache import CacheService

    database = Database(
        teams=Collection([
            {"_id": "team", "slug": "hidden", "status": "archived"},
            {"_id": "team-visible", "slug": "visible", "status": "draft"},
        ]),
        shows=Collection([{"_id": "show", "slug": "hidden", "full_path": "show/hidden", "status": "archived",
                           "old_urls": ["/show/hidden.html"]}]),
    )
    monkeypatch.setattr(redirects, "get_db", AsyncMock(return_value=database))
    monkeypatch.setattr(redirects, "cache_service", CacheService())
    app = FastAPI()
    app.include_router(redirects.router)
    with TestClient(app) as client:
        for path in ("/show/hidden.html", "/kvn/team/hidden.html"):
            response = client.get("/redirects/lookup", params={"path": path})
            assert response.status_code == 200 and response.json() == {"found": False}
        response = client.get("/redirects/lookup", params={"path": "/kvn/team/visible.html"})
        assert response.json() == {"found": True, "new_path": "/kvn/teams/visible", "collection": "pattern"}


def test_public_team_history_hides_archived_team(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routes import competitions

    database = Database(teams=Collection([
        {"_id": "team-archived", "slug": "hidden", "name": "Hidden", "status": "archived"},
        {"_id": "team-draft", "slug": "visible", "name": "Visible", "status": "draft"},
    ]))
    monkeypatch.setattr(competitions, "get_db", AsyncMock(return_value=database))
    monkeypatch.setattr(competitions, "get_current_user", AsyncMock(
        side_effect=lambda request: {"role": "editor"} if request.headers.get("authorization") else None,
    ))
    app = FastAPI()
    app.include_router(competitions.router)
    with TestClient(app) as client:
        assert client.get("/competitions/teams/hidden/participations").status_code == 404
        response = client.get("/competitions/teams/visible/participations")
        assert response.status_code == 200 and response.json()["team"]["id"] == "team-draft"
        response = client.get("/competitions/teams/hidden/participations", headers={"Authorization": "Bearer editor"})
        assert response.status_code == 200 and response.json()["team"]["id"] == "team-archived"


@pytest.fixture(autouse=True)
def anonymous_enrichment(monkeypatch):
    from services import public_html
    monkeypatch.setattr(public_html.LinkResolver, "resolve_document", AsyncMock(side_effect=lambda doc: doc))
    monkeypatch.setattr(public_html, "decorate_document", AsyncMock(side_effect=lambda doc: doc))


@pytest.mark.parametrize("kind,path,fields", [
    ("people", "/people/one", {}), ("articles", "/articles/one", {}), ("news", "/news/one", {}),
    ("teams", "/kvn/teams/one", {"show_id": None}),
    ("teams", "/shows/show/teams/one", {"show_id": "show", "full_path": "show/teams/one"}),
    ("shows", "/shows/show/one", {"full_path": "show/one"}),
    ("kvn", "/kvn/league/one", {"full_path": "kvn/league/one", "page_format": "modules"}),
    ("quizzes", "/quizzes/one", {}), ("cities", "/city/one", {}),
])
def test_entity_and_legacy_alias_resolve_to_same_verified_canonical(kind, path, fields):
    from services.public_pages import load_public_path
    async def check():
        document = {"_id": "id", "slug": "one", "title": "Public", "status": "published", "old_urls": ["/old/one.html"], **fields}
        database = Database({kind: Collection([document])})
        direct = await load_public_path(database, path, options=OPTIONS)
        legacy = await load_public_path(database, "/old/one.html", options=OPTIONS)
        assert direct.metadata.canonical_url == legacy.metadata.canonical_url == "https://humorpedia.ru" + path
    asyncio.run(check())


@pytest.mark.parametrize("path", ["/unknown", "/team/no-such.html", "/shows/missing", "/people/missing"])
def test_unknown_and_missing_legacy_targets_are_real_404(path):
    from services.public_pages import load_public_path
    with pytest.raises(HTTPException) as error:
        asyncio.run(load_public_path(Database(), path, options=OPTIONS))
    assert error.value.status_code == 404


@pytest.mark.parametrize("status", ["archived", "private", "unknown"])
def test_visibility_cannot_be_bypassed_by_alias_or_modern_path(status):
    from services.public_pages import load_public_path
    database = Database(news=Collection([{"_id": "id", "slug": "one", "status": status, "old_urls": ["/old.html"]}]))
    for path in ["/news/one", "/old.html"]:
        with pytest.raises(HTTPException) as error: asyncio.run(load_public_path(database, path, options=OPTIONS))
        assert error.value.status_code == 404


def test_kvn_modules_cannot_leak_or_convert_conflicting_canonical_data():
    from services.public_pages import load_public_path
    doc = {"_id": "id", "slug": "one", "full_path": "kvn/one", "page_format": "modules", "season_data": {"year": 2026}}
    with pytest.raises(HTTPException) as error: asyncio.run(load_public_path(Database(kvn=Collection([doc])), "/kvn/one", options=OPTIONS))
    assert error.value.status_code == 409


def test_catalog_pagination_self_canonical_and_filter_noindex(monkeypatch):
    from services.public_pages import load_public_path
    docs = [{"_id": str(i), "slug": str(i), "title": str(i), "status": "published"} for i in range(30)]
    from services import public_pages
    async def dto(database, kind, *, page, category, parameters):
        return {"items":docs[(page-1)*24:page*24], "total":len(docs), "limit":24}
    monkeypatch.setattr(public_pages, "read_directory", dto)
    async def check():
        db = Database(people=Collection(docs))
        page = await load_public_path(db, "/people", "page=2", options=OPTIONS)
        assert page.metadata.canonical_url == "https://humorpedia.ru/people?page=2"
        assert page.metadata.robots == "index,follow" and len([link for link in page.links if link[1].startswith("/people/")]) == 6
        assert ("Предыдущая страница", "/people") in page.links
        tag = await load_public_path(db, "/tags/one", options=OPTIONS)
        assert tag.metadata.robots == "noindex,follow"
        search = await load_public_path(db, "/search", options=OPTIONS)
        assert search.metadata.robots == "noindex,follow"
    asyncio.run(check())


def test_episode_projection_uses_only_published_public_questions():
    from services.public_pages import load_public_path
    from services.public_html import render_html_page
    show = {"_id": "show", "slug": "show", "full_path": "show", "status": "published", "modules": [
        {"type": "episode_archive", "data": {"archive_key": "kontakty"}}]}
    episodes = [{"_id": "public", "archive_key": "kontakty", "status": "published", "guest": "Guest", "warnings": ["SECRET warning"],
                 "questions": [{"id": "q", "text": "Public question", "answer": "Public answer", "evidence": "SECRET evidence"}]},
                {"_id": "private", "archive_key": "kontakty", "status": "draft", "guest": "SECRET guest", "questions": []}]
    page = asyncio.run(load_public_path(Database(shows=Collection([show]), show_episodes=Collection(episodes)), "/shows/show", options=OPTIONS))
    rendered = render_html_page(page)
    assert "Public question" in rendered and "Public answer" in rendered
    assert "SECRET" not in rendered


def test_articles_page_four_uses_the_same_twelve_item_dto_as_react():
    from services.public_pages import load_public_path
    docs = [{"_id":str(i), "slug":str(i), "title":str(i), "status":"published"} for i in range(1,69)]
    page = asyncio.run(load_public_path(Database(articles=Collection(docs)), "/articles", "page=4", options=OPTIONS))
    actual = [link[1] for link in page.links if link[1].startswith("/articles/")]
    assert actual == ["/articles/"+str(i) for i in range(37,49)]
    assert ("Предыдущая страница", "/articles?page=3") in page.links
    assert ("Следующая страница", "/articles?page=5") in page.links
    assert "Всего материалов: 68" in page.blocks[0].body_text


def test_structured_team_filters_are_forwarded_to_the_existing_reader(monkeypatch):
    from routes import content_teams
    from services.public_reads import read_directory
    from utils.database import get_db
    database=Database()
    async def reader(request=None, skip=0, limit=0, city=None, league=None, year=None, team_type=None, sort=None):
        assert await get_db() is database
        assert request is not None and not request.headers.get("authorization") and not request.headers.get("cookie")
        assert (skip,limit)==(24,24)
        assert (city,league,year,team_type,sort)==("Москва","vl-kvn",2026,"kvn","popular")
        return {"items":[], "total":0, "limit":limit}
    monkeypatch.setattr(content_teams,"list_teams",reader)
    result=asyncio.run(read_directory(database,"teams",page=2,parameters={"city":"Москва","league":"vl-kvn","year":"2026","sort":"popular"}))
    assert result["items"]==[]


@pytest.mark.parametrize("legacy,canonical", [("/index.html","/"),("/contacts.html","/contacts"),("/policy.html","/policy")])
def test_legacy_static_targets_keep_main_content(legacy,canonical):
    from services.public_pages import load_public_path
    from services.html_text import parse_text
    from services.public_html import render_html_page
    page=asyncio.run(load_public_path(Database(),legacy,options=OPTIONS))
    assert page.canonical_path==canonical
    body=render_html_page(page)
    if canonical=="/contacts":
        assert 'href="mailto:admin@humorpedia.ru"' in body
        assert 'href="mailto:marketing@humorpedia.ru"' in body
        assert "vk.com/humorpedia" not in body
        assert "О проекте" not in body
    if canonical=="/policy":
        assert "Обращения в редакцию" in body and "Голоса и оценки" in body
        assert ("форму обратной связи", "/contacts") in parse_text(body)[1]


def test_removed_about_is_404_even_if_a_legacy_document_would_claim_it():
    from services.public_pages import load_public_path
    for path in ('/about', '/about.html'):
        with pytest.raises(HTTPException) as error:
            asyncio.run(load_public_path(Database(sections=Collection([
                {'_id': 'old-about', 'full_path': path, 'title': 'О проекте', 'status': 'published'}
            ])), path, options=OPTIONS))
        assert error.value.status_code == 404


def test_native_footer_has_current_slogan_and_service_support_link():
    from services.html_react_shell import render_react_shell
    from services.public_pages import load_public_path
    page = asyncio.run(load_public_path(Database(), "/contacts", options=OPTIONS))
    template = '<!doctype html><html><head></head><body><div id="root"></div></body></html>'
    body = render_react_shell(page, template)
    footer = body.split('<footer class="hp-native-footer">', 1)[1].split("</footer>", 1)[0]
    assert '/about' not in footer
    assert 'Энциклопедия нашего юмора' in footer
    assert '<a href="/support">Поддержать проект</a>' in footer


@pytest.mark.parametrize('path', ['/support', '/articles/support', '/support.html', '/articles/support.html'])
def test_support_paths_resolve_to_the_existing_content_as_a_service_page(path):
    from services.public_pages import load_public_path

    article = {
        "_id": "support-import", "old_id": 3749, "slug": "support", "status": "published",
        "old_urls": ["/support.html"], "title": "Поддержать проект",
        "modules": [{"type": "text_block", "data": {"content": "<p>Существующий авторский текст.</p>"}}],
    }
    before = deepcopy(article)
    page = asyncio.run(load_public_path(Database(articles=Collection([article])), path, options=OPTIONS))
    assert page.canonical_path == "/support"
    assert page.metadata.canonical_url == 'https://humorpedia.ru/support'
    assert page.metadata.og_type == 'website'
    assert page.heading == "Поддержать проект"
    assert any('Существующий авторский текст.' in block.body_text for block in page.blocks)
    assert article == before


def test_jury_page_reuses_the_actual_statistics_dto(monkeypatch):
    from routes import content_kvn
    from services.public_pages import load_public_path
    from services.public_html import render_html_page
    async def reader(league_slug="vl-kvn",min_year=None,max_year=None,request=None):
        assert request is not None and not request.headers.get("authorization") and league_slug=="vl-kvn"
        return {"jury_members":[{"name":"Judge","games_count":2,"years":[2011],"games":[{"year":2011,"season_name":"Season","stage_name":"Stage","game_name":"Game","game_date":"2011-02-13","teams":["one"]}]}],"team_names":{"one":"One"}}
    monkeypatch.setattr(content_kvn,"get_kvn_jury_stats",reader)
    page=asyncio.run(load_public_path(Database(),"/kvn/vl-kvn/vl-jury",options=OPTIONS))
    body=render_html_page(page)
    for text in ["Judge","2011-02-13","Stage","Game","/kvn/teams/one"]: assert text in body


def test_archived_poll_html_is_historical_anonymous_and_has_no_vote_controls():
    from services.public_pages import load_public_path
    from services.public_html import render_html_page
    article={"_id":"archive", "slug":"archive", "title":"Archive", "status":"published", "modules":[{"type":"poll","data":{"poll_id":"poll"}}]}
    poll={"_id":"poll", "question":"Historic question", "status":"published", "archive_mode":True, "voter_ids":["SECRET voter"], "options":[{"id":"a","text":"One","historical_votes":3},{"id":"b","text":"Two","historical_votes":1}]}
    class ForbiddenVotes:
        def __getattr__(self, name): raise AssertionError("Archive must not read voter identities or live votes")
    db=Database(articles=Collection([article]), polls=Collection([poll]), poll_votes=ForbiddenVotes())
    page=asyncio.run(load_public_path(db,"/articles/archive",options=OPTIONS))
    body=render_html_page(page)
    for text in ["Historic question","Исторические результаты","One","Two","75.0%","Всего голосов: 4"]: assert text in body
    assert "SECRET" not in body and '<input' not in body and '<button' not in body
    poll['status']='draft'
    hidden=render_html_page(asyncio.run(load_public_path(db,"/articles/archive",options=OPTIONS)))
    assert "Historic question" not in hidden


def test_open_poll_html_hides_historical_counts_even_with_legacy_early_results_flag():
    from services.public_pages import load_public_path
    from services.public_html import render_html_page

    article = {
        "_id": "open", "slug": "open", "title": "Опрос", "status": "published",
        "modules": [{"type": "poll", "data": {"poll_id": "poll"}}],
    }
    poll = {
        "_id": "poll", "question": "Кто победит?", "status": "published",
        "show_results_before_vote": True,
        "options": [{"id": "a", "text": "Первый", "historical_votes": 23}],
    }

    class ForbiddenVotes:
        def __getattr__(self, name):
            raise AssertionError("Публичный HTML открытого опроса запросил сведения о голосах")

    db = Database(articles=Collection([article]), polls=Collection([poll]), poll_votes=ForbiddenVotes())
    page = asyncio.run(load_public_path(db, "/articles/open", options=OPTIONS))
    body = render_html_page(page)
    assert "Кто победит?" in body and "Первый" in body
    assert "Всего голосов" not in body and "100.0%" not in body


def test_actual_people_reader_receives_anonymous_request_and_no_writers():
    from services.public_reads import invoke_public_read
    result=asyncio.run(invoke_public_read(Database(),"people",skip=0,limit=24))
    assert result["items"]==[] and result["total"]==0


def test_actual_search_reader_is_reused_under_http_rate_limit_wrapper(monkeypatch):
    import functools,inspect
    from routes import content_search
    from services.public_reads import invoke_public_read
    actual=inspect.unwrap(content_search.search_all)
    @functools.wraps(actual)
    async def http_wrapper(*args,**kwargs):
        raise AssertionError("Internal HTML read must not consume shared HTTP-client quota")
    monkeypatch.setattr(content_search,"search_all",http_wrapper)
    result=asyncio.run(invoke_public_read(Database(),"search",q="needle",types=None,limit=100))
    assert result.get("total",0)==0


def test_native_search_reads_the_flat_api_result_and_labels_equal_team_names(monkeypatch):
    from services import public_pages
    async def reader(db, kind, **kwargs):
        assert kind == "search" and kwargs["q"] == "Союз"
        return {"team": [
            {"slug": "soyuz", "title": "Союз", "facts": {"Город": "Тюмень"}},
            {"slug": "soyuz", "title": "Союз", "show_id": "zvezdy-ntv",
             "full_path": "zvezdy-ntv/teams/soyuz", "show": {"title": "Звёзды"}},
        ]}
    monkeypatch.setattr(public_pages, "invoke_public_read", reader)
    page = asyncio.run(public_pages.load_public_path(Database(), "/search", "q=Союз", options=OPTIONS))
    assert len([link for link in page.links if not link[1].startswith('/search?')]) == 2
    assert page.links[0] == ("Союз · КВН · Тюмень", "/kvn/teams/soyuz")
    assert page.links[1] == ("Союз · Звёзды", "/shows/zvezdy-ntv/teams/soyuz")
    assert page.blocks[0].body_text == "Найдено материалов: 2"


def test_city_legacy_search_query_matches_the_react_catalog(monkeypatch):
    from routes import cities
    from services.public_pages import load_public_path
    async def reader(request,skip=0,limit=0,search=None,status=None):
        assert search=="Москва" and limit==24 and status.value=="published"
        assert not request.headers.get("authorization") and not request.headers.get("cookie")
        return {"items":[{"_id":"moscow","slug":"moscow","title":"Москва","status":"published"}],"total":1,"limit":24}
    monkeypatch.setattr(cities,"list_cities",reader)
    page=asyncio.run(load_public_path(Database(),"/city","search=Москва",options=OPTIONS))
    assert ("Москва","/city/moscow") in page.links
    assert page.metadata.robots=="noindex,follow"



def test_canonical_roster_uses_public_team_data_fallback_but_preserves_season_values():
    from services.public_pages import load_public_path
    season = {"_id":"vl-2019", "slug":"vl-2019", "title":"Season", "full_path":"kvn/vl-kvn/vl-2019", "status":"published", "season_data":{
        "all_teams":[{"name":"НАТЕ", "slug":"nate"}, {"name":"Season-owned name", "slug":"owned", "city":""},
                     {"name":"Historical name", "slug":"historical", "city":"Historical city"}, "legacy", {"slug":"archived"}]}}
    teams = [{"_id":"nate", "slug":"nate", "name":"НАТЕ current", "status":"published", "show_id":None, "facts":{"Город":"ст. Брюховецкая"}},
             {"_id":"owned", "slug":"owned", "name":"Current name", "status":"published", "facts":{"Город":"Current city"}},
             {"_id":"historical", "slug":"historical", "name":"Current name", "status":"published", "facts":{"Город":"Current city"}},
             {"_id":"legacy", "slug":"legacy", "title":"Legacy title", "status":"published", "facts":{"город":"<b>Legacy city</b><br>Other city"}},
             {"_id":"archived", "slug":"archived", "name":"ARCHIVED_NAME_SECRET", "status":"archived", "facts":{"Город":"ARCHIVED_CITY_SECRET"}},
             {"_id":"show-team", "slug":"nate", "name":"SHOW_TEAM_SECRET", "status":"published", "show_id":"other-show", "facts":{"Город":"SHOW_CITY_SECRET"}}]
    database = Database(kvn=Collection([season]), teams=Collection(teams))
    before = deepcopy((database.kvn.documents, database.teams.documents))
    page = asyncio.run(load_public_path(database,"/kvn/vl-kvn/vl-2019",options=OPTIONS))
    roster = next(block for block in page.blocks if block.heading == "Команды-участники")
    assert len(roster.table) == 6
    assert str(roster.table[1][0]) == '<a href="/kvn/teams/nate">НАТЕ</a>'
    assert str(roster.table[1][1]) == "ст. Брюховецкая"
    assert str(roster.table[2][0]) == '<a href="/kvn/teams/owned">Season-owned name</a>'
    assert str(roster.table[2][1]) == ""
    assert str(roster.table[3][1]) == "Historical city"
    assert str(roster.table[4][0]) == '<a href="/kvn/teams/legacy">Legacy title</a>'
    assert str(roster.table[4][1]) == "Legacy city, Other city"
    assert str(roster.table[5][1]) == ""
    assert "SECRET" not in str(roster.table)
    assert (database.kvn.documents, database.teams.documents) == before



def test_team_participations_html_reuses_actual_public_reader_without_writes():
    from services.public_pages import load_public_path
    team={"_id":"actual-id","id":"business-id","slug":"one","title":"Team","status":"published"}
    rows=[
        {"_id":"season-public","team_id":"actual-id","kind":"season","season_status":"published","season_id":"public","tournament_id":"league","season_year":2022,"season_title":"Public season","season_path":"kvn/league/2022","best_stage_code":"final"},
        {"_id":"game-public","team_id":"actual-id","kind":"game","season_status":"published","season_id":"public","tournament_id":"league","season_year":2022,"stage_name":"Final","game_name":"Public game","date":"2022-04-03","place":2,"participants_count":4,"total":2.125},
        {"_id":"season-draft","team_id":"actual-id","kind":"season","season_status":"draft","season_id":"draft","tournament_id":"league","season_year":2023,"season_title":"DRAFT_SECRET"},
        {"_id":"game-draft","team_id":"actual-id","kind":"game","season_status":"draft","season_id":"draft","tournament_id":"league","season_year":2023,"game_name":"DRAFT_GAME_SECRET"},
        {"_id":"other-team","team_id":"other-id","kind":"season","season_status":"published","season_id":"other","tournament_id":"league","season_year":2024,"season_title":"OTHER_TEAM_SECRET"}]
    tournament={"_id":"league","title":"League","page_path":"kvn/league","order":1}
    database=Database(teams=Collection([team]),participations=Collection(rows),tournaments=Collection([tournament]))
    before=deepcopy((database.teams.documents,database.participations.documents,database.tournaments.documents))
    page=asyncio.run(load_public_path(database,"/kvn/teams/one",options=OPTIONS))
    block=next(block for block in page.blocks if block.anchor_id=="section-participations")
    fragment=str(block.body_html)
    assert 'href="/kvn/league/2022">League</a>' in fragment and "Public game" in fragment and "Финалист" in fragment
    assert "03.04.2022" in fragment and "2 из 4" in fragment and "2,13" in fragment
    assert "SECRET" not in fragment
    assert (database.teams.documents,database.participations.documents,database.tournaments.documents)==before


@pytest.mark.parametrize("stage_name,game_name,stage_label,game_label", [
    ("Четвертьфиналы", "Третий четвертьфинал", "1/4 финала", "Третья 1/4 финала"),
    ("Полуфиналы", "Первый полуфинал", "1/2 финала", "Первая 1/2 финала"),
    ("Четвертьфинала", "Вторая игра 1 / 4 финала", "1/4 финала", "Вторая 1/4 финала"),
    ("1/8 финала", "Вторая игра 1/8 финала", "1/8 финала", "Вторая 1/8 финала"),
    ("Финал", "Первый финал", "Финал", "Первый финал"),
    ("Утешительный полуфинал", "Финал 1", "Утешительный полуфинал", "Финал 1"),
])
def test_kvn_team_public_reader_formats_legacy_labels_without_database_writes(
    stage_name, game_name, stage_label, game_label,
):
    from services.public_pages import load_public_path
    database = Database(
        teams=Collection([{"_id": "team", "slug": "one", "title": "Команда", "status": "published"}]),
        participations=Collection([
            {"_id": "season", "team_id": "team", "kind": "season", "season_status": "published",
             "season_id": "public", "tournament_id": "league", "season_year": 2022,
             "season_title": "Сезон", "season_path": "kvn/league/2022", "best_stage_code": "final"},
            {"_id": "game", "team_id": "team", "kind": "game", "season_status": "published",
             "season_id": "public", "tournament_id": "league", "game_id": "legacy/game",
             "stage_name": stage_name, "game_name": game_name, "place": 2,
             "participants_count": 4, "total": 2.125},
        ]),
        tournaments=Collection([{"_id": "league", "title": "Лига", "page_path": "kvn/league"}]),
    )
    before = deepcopy((database.teams.documents, database.participations.documents, database.tournaments.documents))
    page = asyncio.run(load_public_path(database, "/kvn/teams/one", options=OPTIONS))
    fragment = str(next(block for block in page.blocks if block.anchor_id == "section-participations").body_html)
    assert f"<td>{stage_label}</td>" in fragment
    assert f'href="/kvn/league/2022#game-legacy%2Fgame">{game_label}</a>' in fragment
    assert "Финалист" in fragment and "2 из 4" in fragment and "2,13" in fragment
    assert (database.teams.documents, database.participations.documents, database.tournaments.documents) == before
