"""Optional native HTML registration. The existing application owns every writer."""
import logging
from dataclasses import asdict, replace
from urllib.parse import unquote
from fastapi import APIRouter, FastAPI, HTTPException, Request
from pymongo.errors import PyMongoError
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from services.public_html import load_html_page
from services.html_react_shell import render_native_error, render_react_shell
from services.public_design_shell import load_section_navigation, uses_native_design
from services.public_html_dispatch import metadata_options, resolve_legacy_html, resolve_public_html
from services.public_html_release import load_html_release, ReleaseError
from routes.html_pilot import error_response
from services.search_discovery import render_robots, render_sitemap, SitemapError
from utils.database import get_db

logger = logging.getLogger(__name__)

def register_public_html(app: FastAPI, settings) -> None:
    if not settings.enabled:
        return
    app.state.public_html_settings = settings
    app.state.html_page_metadata = metadata_options(settings)
    try:
        app.state.public_html_release = load_html_release(settings.build_dir)
    except ReleaseError:
        logger.exception("Public HTML release validation failed")
        app.state.public_html_release = None
    router = APIRouter()
    options = metadata_options(settings)

    def matching(request):
        release = app.state.public_html_release
        return release is not None and request.headers.get("X-Humorpedia-Release") == release.release_id

    def public_error(status):
        release = app.state.public_html_release
        return HTMLResponse(
            render_native_error(status, release.template_html if release else None),
            status_code=status,
            headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex,follow"},
        )

    async def response(page, *, redirect=False):
        headers = {"Cache-Control":"no-store", "X-Robots-Tag":page.metadata.robots}
        if redirect:
            return RedirectResponse(page.metadata.canonical_url, status_code=301, headers=headers)
        section_links = ()
        if uses_native_design(page.requested_path or page.canonical_path):
            try:
                section_links = await load_section_navigation(await get_db())
            except PyMongoError:
                logger.warning("Could not load section navigation", exc_info=True)
        return HTMLResponse(render_react_shell(page, app.state.public_html_release.template_html, section_links=section_links), headers=headers)

    async def detail(kind, slug, request):
        if not matching(request):
            return public_error(503)
        try:
            try:
                page = await load_html_page(kind, slug, **options)
            except HTTPException as exc:
                if exc.status_code != 404:
                    raise
                # ASGI request.path is already decoded; resolver takes the original URI.
                raw = request.scope.get("raw_path", request.url.path.encode()).decode("ascii")
                legacy = await resolve_legacy_html(raw, settings=settings)
                return await response(legacy.page, redirect=True) if legacy.kind == "redirect" else public_error(
                    503 if legacy.kind == "unavailable" else 404)
            raw_path = request.scope.get("raw_path", request.url.path.encode()).decode("ascii")
            requested = raw_path + ("?" + request.url.query if request.url.query else "")
            return await response(replace(page, requested_path=requested), redirect=request.url.path != unquote(page.canonical_path))
        except Exception:
            logger.exception("Public HTML read failed")
            return public_error(503)

    @router.api_route("/people/{slug}", methods=["GET", "HEAD"])
    @router.api_route("/people/{slug}/", methods=["GET", "HEAD"], include_in_schema=False)
    async def person(slug: str, request: Request):
        result = await detail("people", slug, request)
        if request.method == "HEAD": result.body = b""
        return result

    @router.api_route("/articles/{slug}", methods=["GET", "HEAD"])
    @router.api_route("/articles/{slug}/", methods=["GET", "HEAD"], include_in_schema=False)
    async def article(slug: str, request: Request):
        result = await detail("articles", slug, request)
        if request.method == "HEAD": result.body = b""
        return result

    @router.get("/_internal/public-html/state", include_in_schema=False)
    async def state(request: Request):
        if not matching(request):
            return error_response(503)
        return JSONResponse({"status":"ready", "indexing_enabled":settings.indexing_enabled},
            headers={"Cache-Control":"no-store", "X-Humorpedia-Release":app.state.public_html_release.release_id})

    @router.api_route("/_internal/public-html/dispatch", methods=["GET", "HEAD"], include_in_schema=False)
    async def dispatch(request: Request):
        if not matching(request):
            return error_response(503)
        result = await resolve_public_html(request.headers.get("X-Humorpedia-Original-URI", ""), settings=settings)
        if result.kind in {"page", "redirect"}:
            result_response = await response(result.page, redirect=result.kind == "redirect")
        elif result.kind == "no_match":
            result_response = public_error(404)
        else:
            result_response = public_error(404 if result.kind == "known_unavailable" else 503)
        if request.method == "HEAD":
            result_response.body = b""
        return result_response

    @router.api_route("/robots.txt", methods=["GET", "HEAD"])
    async def robots(request: Request):
        if not matching(request):
            return error_response(503)
        result = Response(render_robots(settings), media_type="text/plain; charset=utf-8", headers={"Cache-Control":"no-store"})
        if request.method == "HEAD": result.body = b""
        return result

    @router.api_route("/sitemap.xml", methods=["GET", "HEAD"])
    async def sitemap(request: Request):
        if not matching(request):
            return error_response(503)
        try:
            # Closed crawl never touches Mongo.
            data = await render_sitemap(await get_db() if settings.indexing_enabled else None, settings=settings)
            result = Response(data, media_type="application/xml; charset=utf-8", headers={"Cache-Control":"no-store"})
            if request.method == "HEAD": result.body = b""
            return result
        except Exception:
            logger.exception("Sitemap unavailable")
            return error_response(503)

    @router.get("/api/public-page-metadata", include_in_schema=False)
    async def public_metadata(request: Request, path: str):
        if not matching(request):
            return JSONResponse({"status": "network_error"}, status_code=503, headers={"Cache-Control": "no-store"})
        result = await resolve_public_html(path, settings=settings)
        if result.kind in {"page", "redirect"}:
            return JSONResponse({"status": "ready", "metadata": asdict(result.page.metadata), "canonical_path": result.page.canonical_path}, headers={"Cache-Control": "no-store"})
        status = 503 if result.kind == "unavailable" else 404
        return JSONResponse({"status": "network_error" if status == 503 else "not_found"}, status_code=status, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex,follow"})

    @router.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def public_route(path: str, request: Request):
        if not matching(request):
            result = public_error(503)
        else:
            raw = request.scope.get("raw_path", request.url.path.encode()).decode("ascii")
            uri = raw + ("?" + request.url.query if request.url.query else "")
            resolved = await resolve_public_html(uri, settings=settings)
            result = await response(resolved.page, redirect=resolved.kind == "redirect") if resolved.kind in {"page", "redirect"} else public_error(503 if resolved.kind == "unavailable" else 404)
        if request.method == "HEAD": result.body = b""
        return result

    app.include_router(router)
