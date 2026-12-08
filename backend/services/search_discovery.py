"""Live, bounded discovery of canonical published pages across public families."""
from xml.sax.saxutils import escape
from services.page_metadata import canonical_document_url
from services.public_static_pages import STATIC_CONTENT_PATHS
from fastapi import HTTPException
from services.service_pages import is_removed_path

PUBLIC_KINDS = ("people", "articles", "news", "teams", "shows", "quizzes", "cities", "kvn", "sections")
PUBLISHED_STATIC_PATHS = (
    "/", "/people", "/articles", "/news", "/teams", "/shows", "/quizzes", "/city",
    *STATIC_CONTENT_PATHS, "/kvn/vl-kvn/vl-jury",
    "/teams/zvezdy-ntv", "/teams/igra", "/teams/liga-gorodov", "/teams/improv-teams",
)
SITEMAP_FIELDS = {"_id":1, "slug":1, "status":1, "full_path":1, "show_id":1, "page_format":1, "season_data":1}
MAX_URLS = 50000
MAX_BYTES = 52428800
class SitemapError(ValueError):
    pass

def render_robots(settings) -> str:
    if not settings.indexing_enabled:
        return "User-agent: *\nDisallow: /\n"
    return ("User-agent: *\nDisallow: /admin\nDisallow: /preview\nDisallow: /search\n"
            f"Sitemap: {settings.site_origin}/sitemap.xml\n")

async def render_sitemap(db, *, settings) -> bytes:
    parts = [b'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n']
    end = b"</urlset>\n"
    size = len(parts[0]) + len(end)
    seen = set()
    try:
        if settings.indexing_enabled:
            for kind in PUBLIC_KINDS:
                cursor = db[kind].find({"status":"published"}, SITEMAP_FIELDS).sort("_id",1).batch_size(500)
                async for doc in cursor:
                    if is_removed_path(doc.get("full_path")):
                        continue
                    try:
                        if kind == "kvn" and doc.get("page_format") == "modules":
                            from services.kvn_page_format import validate_modules_page
                            await validate_modules_page(db, doc)
                        if kind == "sections" and not doc.get("full_path"):
                            continue
                        url = canonical_document_url("kvn" if kind == "sections" else kind, doc, site_origin=settings.site_origin)
                    except HTTPException as exc:
                        if exc.status_code == 409:
                            continue
                        raise
                    except (ValueError, TypeError):
                        continue
                    if len(url) > 2048 or url in seen:
                        continue
                    seen.add(url)
                    line = ("<url><loc>" + escape(url) + "</loc></url>\n").encode("utf-8")
                    size += len(line)
                    if len(seen) > MAX_URLS or size > MAX_BYTES:
                        raise SitemapError("Sitemap exceeds single document limits")
                    parts.append(line)
            for path in PUBLISHED_STATIC_PATHS:
                url = settings.site_origin + path
                if url in seen:
                    continue
                seen.add(url)
                line = ("<url><loc>" + escape(url) + "</loc></url>\n").encode("utf-8")
                size += len(line)
                if len(seen) > MAX_URLS or size > MAX_BYTES:
                    raise SitemapError("Sitemap exceeds single document limits")
                parts.append(line)
        if size > MAX_BYTES:
            raise SitemapError("Sitemap exceeds single document limits")
        return b"".join([*parts, end])
    except SitemapError:
        raise
    except Exception as exc:
        raise SitemapError("Search discovery unavailable") from exc
