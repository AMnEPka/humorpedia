"""Accessible public navigation and search for the server-rendered document."""
from html import escape
from urllib.parse import parse_qs, unquote, urlsplit

from services.html_text import safe_url


DESIGN_THEME_SCRIPT = '<script src="/design-p4/native-theme.js"></script>'

_NAVIGATION = (
    ("Новости", "/news"), ("Статьи", "/articles"), ("Люди", "/people"),
    ("КВН", "/kvn"), ("Команды", "/teams"), ("Шоу", "/shows"),
    ("География", "/city"), ("Квизы", "/quizzes"), ("Контакты", "/contacts"),
)

_FOOTER = (
    ("О проекте", "/about"), ("Поддержать проект", "/articles/support"), ("Контакты", "/contacts"),
    ("Конфиденциальность", "/policy"),
)


async def load_section_navigation(db):
    sections = await db.sections.find(
        {"status": "published", "in_main_menu": True},
        {"_id": 0, "full_path": 1, "menu_title": 1, "title": 1},
    ).sort([("order", 1), ("full_path", 1)]).to_list(None)
    paths = {path for _, path in _NAVIGATION} | {"/kvn/teams", "/teams/kvn"}
    links = []
    for section in sections:
        href = safe_url(section.get("full_path"), fragment=False)
        if not href or not href.startswith("/"):
            continue
        href = href.rstrip("/")
        path = unquote(href)
        if not path or path.startswith("//") or "?" in path or "#" in path or path in paths:
            continue
        if path.split("/")[1].lower() in {"admin", "api", "assets", "media", "preview", "static", "uploads", "_internal"}:
            continue
        label = str(section.get("menu_title") or "").strip() or str(section.get("title") or "").strip()
        if label:
            links.append((label, href))
            paths.add(path)
    return links


def _links(pages, current=""):
    def make_link(label, path):
        active = ' aria-current="page"' if current == path else ""
        return f'<a href="{escape(path, quote=True)}"{active}>{escape(label)}</a>'

    return "".join(make_link(label, path) for label, path in pages)


def _query_parameters(path):
    try:
        return parse_qs(urlsplit(path).query, max_num_fields=50)
    except ValueError:
        return {}


def uses_native_design(path):
    return _query_parameters(path).get("design", [""])[0] not in {"classic", "off"}


def render_native_design(body, path="/", *, section_links=()):
    route = unquote(urlsplit(path).path).rstrip("/") or "/"
    query = escape(_query_parameters(path).get("q", [""])[0][:200], quote=True) if route == "/search" else ""
    items = (*_NAVIGATION, *section_links)

    def matches(href):
        target = unquote(href)
        return route == target or route.startswith(target + "/") or (
            target == "/teams" and (route == "/kvn/teams" or route.startswith("/kvn/teams/"))
        )

    current = max((href for _, href in items if matches(href)), key=len, default="")
    navigation = _links(items, current)
    logo = '<img src="/design-p4/logo.svg" width="236" height="48" alt="Humorpedia">'
    return "".join((
        '<a class="hp-native-skip" href="#hp-native-content">Перейти к содержанию</a>',
        '<header class="hp-native-header"><div class="hp-native-frame hp-native-header-row">',
        f'<a class="hp-native-logo" href="/" aria-label="Humorpedia — на главную">{logo}</a>',
        '<form class="hp-native-search" role="search" action="/search" method="get">',
        '<input type="search" name="q" aria-label="Поиск по энциклопедии" '
        f'placeholder="Поиск по humorpedia" minlength="2" maxlength="200" value="{query}">',
        '<button type="submit" aria-label="Найти"></button></form>',
        f'<nav class="hp-native-nav" aria-label="Разделы сайта">{navigation}</nav>',
        '<details class="hp-native-menu"><summary aria-label="Разделы сайта">☰</summary>',
        f'<nav aria-label="Разделы сайта">{navigation}</nav></details></div></header>',
        '<div id="hp-native-content" class="hp-native-frame hp-native-content" tabindex="-1">',
        body,
        '</div><footer class="hp-native-footer">',
        '<a href="/" aria-label="Humorpedia — на главную">Humorpedia</a>',
        f'<nav aria-label="Информация">{_links(_FOOTER)}</nav></footer>',
    ))
