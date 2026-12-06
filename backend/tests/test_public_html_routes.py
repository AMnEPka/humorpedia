import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock
import httpx
import pytest
from fastapi import FastAPI, HTTPException
from services.public_html_config import load_public_html_settings
from tests.test_public_html_release import make_release
from tests.test_public_pages import Collection, Database

def config(tmp_path):
    make_release(tmp_path)
    return load_public_html_settings({"PUBLIC_HTML_ENABLED":"true", "PUBLIC_HTML_BUILD_DIR":str(tmp_path),
                                     "PUBLIC_HTML_DEFAULT_IMAGE_URL":"/media/share.png"})

def test_disabled_registers_nothing_and_keeps_metadata_absent():
    from routes.public_html import register_public_html
    app=FastAPI()
    paths=[r.path for r in app.routes]
    register_public_html(app, load_public_html_settings({}))
    assert [r.path for r in app.routes] == paths
    assert not hasattr(app.state, "html_page_metadata")

def test_detail_statuses_and_zero_html_views(monkeypatch, tmp_path):
    from routes import public_html as routes
    from services import public_html_dispatch as dispatch
    from services.page_metadata import build_page_metadata
    from services.public_html import HtmlPage, TextBlock
    cfg=config(tmp_path)
    async def load(kind, slug, **options):
        if slug in {"archived", "private", "unknown"}: raise HTTPException(404)
        if slug == "failure": raise RuntimeError("DB unavailable")
        document={"title":"Альфа", "slug":"alpha" if slug=="id" else slug, "status":"published"}
        meta=build_page_metadata(kind, document, **options)
        return HtmlPage(meta, "Альфа", (TextBlock("", "Основной текст"),), (), (), "/"+kind+"/"+document["slug"], ())
    monkeypatch.setattr(routes, "load_html_page", load)
    monkeypatch.setattr(dispatch, "load_html_page", load)
    db=MagicMock()
    async def find(query, projection=None):
        if query.get("slug") == "alpha":
            return {"_id":"id", "slug":"alpha", "status":"published"}
        old=query.get("old_urls")
        return {"_id":"private", "slug":"private", "status":"private"} if old=="/private-old" else {"_id":"id", "slug":"alpha", "status":"published"} if old in {"/legacy", "/old&name"} else None
    db.__getitem__.return_value.find_one=AsyncMock(side_effect=find)
    db.sections=db.__getitem__.return_value
    from services import public_pages
    async def project(kind, slug, *, document=None, database=None, **options):
        return await load(kind, slug, **options)
    monkeypatch.setattr(public_pages, "load_html_page", project)
    monkeypatch.setattr(dispatch, "get_db", AsyncMock(return_value=db))
    monkeypatch.setattr(routes, "get_db", AsyncMock(return_value=Database()))
    app=FastAPI()
    routes.register_public_html(app,cfg)
    assert set(app.state.html_page_metadata)=={"site_origin","indexing_enabled","default_image_url"}
    assert not any("__html_pilot__" in r.path for r in app.routes)
    release=app.state.public_html_release.release_id
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://evil.example",
                                     headers={"X-Humorpedia-Release":release, "Authorization":"Bearer staff"}) as client:
            for slug,code in [("alpha",200),("id",301),("archived",404),("private",404),("unknown",404),("failure",503)]:
                r=await client.get("/people/"+slug)
                assert r.status_code==code, (slug,r.text)
                assert r.headers["cache-control"]=="no-store"
                assert "noindex" in r.headers["x-robots-tag"]
                head=await client.head("/people/"+slug)
                assert head.status_code==code and not head.content
            assert (await client.get("/people/alpha",headers={"X-Humorpedia-Release":"wrong"})).status_code==503
            assert (await client.get("/people/id")).headers["location"]=="https://humorpedia.ru/people/alpha"
            assert (await client.get("/_internal/public-html/state")).headers["X-Humorpedia-Release"]==release
            for uri, code in [("/legacy?utm=x",301),("/old%26name?q=1",301),("/private-old",404),("/missing-old",404),
                              ("/%61pi/people",404),("/%61dmin/x",404)]:
                r=await client.get("/_internal/public-html/dispatch",headers={"X-Humorpedia-Original-URI":uri})
                assert r.status_code==code,(uri,r.text)
                h=await client.head("/_internal/public-html/dispatch",headers={"X-Humorpedia-Original-URI":uri})
                assert h.status_code==code and not h.content
            db.__getitem__.return_value.find_one.side_effect=RuntimeError("DB down")
            assert (await client.get("/_internal/public-html/dispatch",headers={"X-Humorpedia-Original-URI":"/legacy"})).status_code==503
    asyncio.run(check())

def test_invalid_release_keeps_api_alive(tmp_path):
    from routes.public_html import register_public_html
    cfg=config(tmp_path)
    (tmp_path/"assets/chunk.js").unlink()
    app=FastAPI()
    @app.get("/api/health")
    def health(): return {"status":"ok"}
    register_public_html(app,cfg)
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
            assert (await client.get("/api/health")).status_code==200
            for url in ["/people/a","/_internal/public-html/state"]:
                r=await client.get(url)
                assert r.status_code==503 and "noindex" in r.headers["x-robots-tag"]
    asyncio.run(check())

def test_optional_html_readiness_is_conditional(monkeypatch, tmp_path):
    from routes import health
    from fastapi.testclient import TestClient
    from unittest.mock import AsyncMock
    monkeypatch.setattr(health, "get_db", AsyncMock(return_value=object()))
    monkeypatch.setattr(health, "check_readiness", AsyncMock(side_effect=lambda *a, **k: {"status":"ready","checks":{"mongodb":"ok","indexes":"ok","package_storage":"ok"}}))
    app=FastAPI()
    app.include_router(health.router,prefix="/api")
    with TestClient(app) as client:
        assert "public_html" not in client.get("/api/ready").json()["checks"]
        app.state.public_html_settings=object()
        app.state.public_html_release=None
        r=client.get("/api/ready")
        assert r.status_code==503 and r.json()["checks"]["public_html"]=="error"
        app.state.public_html_release=object()
        assert client.get("/api/ready").status_code==200


def test_all_family_http_and_metadata_use_anonymous_visibility_and_head_headers(monkeypatch, tmp_path):
    from routes import public_html as routes
    from services import public_html_dispatch as dispatch, public_html
    database = Database(news=Collection([{"_id": "one", "slug": "one", "title": "Public news", "status": "published", "old_urls": ["/novosti/one.html"], "modules": [{"type": "text_block", "data": {"content": "Visible news"}}]}]))
    monkeypatch.setattr(dispatch, "get_db", AsyncMock(return_value=database))
    monkeypatch.setattr(routes, "get_db", AsyncMock(return_value=database))
    monkeypatch.setattr(public_html.LinkResolver, "resolve_document", AsyncMock(side_effect=lambda doc: doc))
    monkeypatch.setattr(public_html, "decorate_document", AsyncMock(side_effect=lambda doc: doc))
    app=FastAPI(); routes.register_public_html(app, config(tmp_path))
    release=app.state.public_html_release.release_id
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"X-Humorpedia-Release":release}, cookies={"admin_token":"irrelevant"}) as client:
            direct=await client.get("/news/one")
            assert direct.status_code==200 and "Visible news" in direct.text and "html-pilot-fallback" in direct.text
            head=await client.head("/news/one")
            assert head.status_code==200 and not head.content and head.headers["content-length"]==direct.headers["content-length"]
            old=await client.get("/novosti/one.html")
            assert old.status_code==301 and old.headers["location"]=="https://humorpedia.ru/news/one"
            assert (await client.get("/unknown")).status_code==404
            assert (await client.get("/news/unknown")).status_code==404
            data=await client.get("/api/public-page-metadata", params={"path":"/news/one"})
            assert data.status_code==200 and data.json()["metadata"]["canonical_url"]=="https://humorpedia.ru/news/one"
            assert (await client.get("/api/public-page-metadata", params={"path":"/unknown"})).status_code==404
            assert (await client.get("/api/public-page-metadata", params={"path":"/news/one"}, headers={"X-Humorpedia-Release":"wrong"})).status_code==503
            assert (await client.get("/news/one",headers={"X-Humorpedia-Release":"wrong"})).status_code==503
        dispatch.get_db.side_effect=RuntimeError("database unavailable")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", headers={"X-Humorpedia-Release":release}) as client:
            assert (await client.get("/unknown")).status_code==503
    asyncio.run(check())


def test_dispatch_shell_preserves_requested_identity_for_tracking_and_unsorted_queries(monkeypatch,tmp_path):
    import html
    from routes import public_html as routes
    from services import public_html_dispatch as dispatch, public_html
    docs=[{"_id":"one", "slug":"one", "title":"One", "status":"published", "modules":[]}]
    database=Database(news=Collection(docs),articles=Collection(docs))
    monkeypatch.setattr(dispatch,"get_db",AsyncMock(return_value=database))
    monkeypatch.setattr(routes,"get_db",AsyncMock(return_value=database))
    monkeypatch.setattr(public_html.LinkResolver,"resolve_document",AsyncMock(side_effect=lambda doc:doc))
    monkeypatch.setattr(public_html,"decorate_document",AsyncMock(side_effect=lambda doc:doc))
    app=FastAPI();routes.register_public_html(app,config(tmp_path))
    release=app.state.public_html_release.release_id
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test",headers={"X-Humorpedia-Release":release}) as client:
            for uri,canonical in [("/news/one?utm_source=tracking","https://humorpedia.ru/news/one"),("/articles?z=2&page=1","https://humorpedia.ru/articles?page=1&z=2")]:
                result=await client.get("/_internal/public-html/dispatch",headers={"X-Humorpedia-Original-URI":uri})
                assert result.status_code==200
                assert 'data-path="'+html.escape(uri,quote=True)+'"' in result.text
                assert 'rel="canonical" href="'+html.escape(canonical,quote=True)+'"' in result.text
    asyncio.run(check())


def test_published_section_toggle_updates_json_and_native_menu(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from routes import public_html, sections
    from services import public_html_dispatch

    section = {"full_path": "/editorial", "title": "Редакция", "menu_title": "О редакции", "status": "published", "in_main_menu": False}
    database = Database(sections=Collection([
        section,
        {**section, "full_path": "/secret", "status": "draft", "in_main_menu": True},
        {**section, "full_path": "/kvn/teams", "in_main_menu": True},
    ]))
    for module in (public_html, public_html_dispatch, sections):
        monkeypatch.setattr(module, "get_db", AsyncMock(return_value=database))
    app = FastAPI()
    app.include_router(sections.router, prefix="/api")
    public_html.register_public_html(app, config(tmp_path))
    release = app.state.public_html_release.release_id
    with TestClient(app, headers={"X-Humorpedia-Release": release}) as client:
        for enabled in (False, True, False):
            section["in_main_menu"] = enabled
            api = client.get("/api/sections/navigation/main")
            assert api.status_code == 200 and api.headers["cache-control"] == "no-store"
            assert api.json() == {"items": [{"name": "О редакции", "href": "/editorial"}] if enabled else []}
            page = client.get("/")
            assert page.status_code == 200
            assert page.text.count('<a href="/editorial">О редакции</a>') == (2 if enabled else 0)


def test_enabled_dispatch_reserved_unknowns_are_404_without_database_reads(monkeypatch,tmp_path):
    from routes import public_html as routes
    from services import public_html_dispatch as dispatch
    monkeypatch.setattr(dispatch,"get_db",AsyncMock(side_effect=AssertionError("Reserved namespaces do not read content")))
    app=FastAPI();routes.register_public_html(app,config(tmp_path))
    release=app.state.public_html_release.release_id
    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test",headers={"X-Humorpedia-Release":release}) as client:
            for path in ["/static/missing","/health","/config.js/missing"]:
                result=await client.get("/_internal/public-html/dispatch",headers={"X-Humorpedia-Original-URI":path})
                assert result.status_code==404 and "noindex" in result.headers["x-robots-tag"]
                head=await client.head("/_internal/public-html/dispatch",headers={"X-Humorpedia-Original-URI":path})
                assert head.status_code==404 and not head.content
            for release_header in ({}, {"X-Humorpedia-Release": "previous-build"}):
                request = httpx.Request("GET", "http://test/api/comments/recent", headers=release_header)
                result = await client.send(request)
                assert result.status_code == 404 and result.json()["detail"] == "Not Found"
    asyncio.run(check())
