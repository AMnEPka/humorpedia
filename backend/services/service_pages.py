"""Public service-page identities; editorial source records stay untouched."""
from urllib.parse import unquote, urlsplit

SUPPORT_PATH = "/support"
SUPPORT_SLUG = "support"
SUPPORT_ALIASES = {"/support.html", "/articles/support", "/articles/support.html"}
REMOVED_PATHS = {"/about", "/about.html"}
ARTICLE_FEED_QUERY = {"slug": {"$ne": SUPPORT_SLUG}}


def is_support_article(document):
    return document.get("slug") == SUPPORT_SLUG


def is_removed_path(value):
    try:
        parts = urlsplit(str(value or ""))
        if parts.netloc and parts.hostname not in {"humorpedia.ru", "www.humorpedia.ru", "dev.humorpedia.ru"}:
            return False
        return ("/" + unquote(parts.path).strip("/")) in REMOVED_PATHS
    except ValueError:
        return False


def public_article_url(document):
    return SUPPORT_PATH if is_support_article(document) else f"/articles/{document['slug']}"
