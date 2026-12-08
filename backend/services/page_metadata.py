"""Pure metadata contract shared by the isolated HTML pilot."""
from dataclasses import dataclass
import re
from urllib.parse import quote, urljoin, urlsplit
from services.html_text import plain_text, safe_url
from services.service_pages import is_support_article

@dataclass(frozen=True)
class PageMetadata:
    title: str
    description: str
    canonical_url: str
    og_type: str
    image_url: str
    image_alt: str
    robots: str
    lang: str = "ru"
    locale: str = "ru_RU"

def _value(value):
    return " ".join(value.split()) if isinstance(value, str) else ""

def validate_origin(origin):
    try:
        p = urlsplit(origin)
        if p.scheme != "https" or not p.hostname or p.username or p.password or p.path not in {"", "/"} or p.query or p.fragment or p.port not in {None, 443}:
            raise ValueError("Expected HTTPS site origin")
        return "https://" + p.hostname.lower()
    except (ValueError, TypeError) as error:
        raise ValueError("Expected HTTPS site origin") from error

def _media(value):
    return value.get("url") or value.get("thumbnail") if isinstance(value, dict) else value

def canonical_document_url(kind, document, *, site_origin):
    from services.link_resolver import URL_BUILDERS

    origin = validate_origin(site_origin)
    if kind not in URL_BUILDERS:
        raise ValueError("Unsupported public content type")
    slug = document.get("slug")
    if not isinstance(slug, str) or not slug or slug in {".", ".."} or any(c.isspace() or c in "/\\?#" or ord(c) < 32 for c in slug):
        raise ValueError("Missing or invalid canonical slug")
    full_path = document.get("full_path")
    if full_path is not None and (not isinstance(full_path, str) or full_path.startswith("//")
            or any(c.isspace() or c in "\\?#" or ord(c) < 32 for c in full_path)
            or any(part in {".", ".."} for part in full_path.split("/"))):
        raise ValueError("Invalid canonical path")
    public_path = URL_BUILDERS[kind](document)
    if not public_path.startswith("/") or public_path.startswith("//"):
        raise ValueError("Invalid public URL builder result")
    return origin + quote(public_path, safe="/")

def build_page_metadata(kind, document, *, site_origin, indexing_enabled, default_image_url):
    canonical = canonical_document_url(kind, document, site_origin=site_origin)
    origin = validate_origin(site_origin)
    seo = document.get("seo") if isinstance(document.get("seo"), dict) else {}
    heading = _value(document.get("title")) or "Humorpedia"
    title = _value(seo.get("meta_title")) or heading
    if not title.lower().endswith("| humorpedia.ru"):
        title += " | humorpedia.ru"
    label = {"people": "Человек", "articles": "Статья", "news": "Новость", "teams": "Команда",
             "shows": "Шоу", "kvn": "КВН", "quizzes": "Квиз", "cities": "Город"}.get(kind, "Страница")
    if kind == "articles" and is_support_article(document):
        label = "Страница"
    description = _value(seo.get("meta_description")) or plain_text(document.get("excerpt")) or f"{label}: {heading}."
    candidates = [seo.get("og_image")]
    if kind == "people":
        candidates += [document.get(k) for k in ("photo", "cover_image", "image", "poster")]
    else:
        modules = sorted((m for m in (document.get("modules") or []) if m.get("visible") is not False), key=lambda m: m.get("order") or 0)
        if modules and modules[0].get("type") == "image":
            candidates.append((modules[0].get("data") or {}).get("url"))
        candidates += [document.get(k) for k in ("cover_image", "image", "photo", "logo", "poster")]
    candidates.append(default_image_url)
    def image_url(value):
        raw = _media(value)
        try:
            relative = isinstance(raw, str) and raw and not urlsplit(raw).scheme and not raw.startswith(("/", "#"))
        except ValueError:
            return None
        if relative:
            raw = "/" + raw
        url = safe_url(raw, fragment=False)
        match = re.search(r"/pattern-(\d)\.(?:jpe?g|png)$", url or "", re.I)
        return f"/media/imported/images/pattern/{match.group(1)}.jpg" if match else url
    image = next((url for v in candidates if (url := image_url(v)) and not url.startswith("#")), None)
    if image is None:
        raise ValueError("Public default image required")
    return PageMetadata(
        title=title, description=description, canonical_url=canonical,
        og_type="article" if kind in {"articles", "news"} and not (kind == "articles" and is_support_article(document)) else "website", image_url=urljoin(origin + "/", image),
        image_alt=plain_text(heading), robots="index,follow" if indexing_enabled and document.get("status") == "published" else "noindex,follow")
