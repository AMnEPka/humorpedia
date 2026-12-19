"""Accessible public navigation and search for the server-rendered document."""
from html import escape
from urllib.parse import parse_qs, unquote, urlsplit

from services.html_text import safe_url
from services.service_pages import is_removed_path


DESIGN_THEME_SCRIPT = '<script src="/design-p4/native-theme.js"></script>'


def render_header_ad_host(*, framed=False):
    host = '<div class="hp-header-ad-host" data-hp-header-ad-host></div>'
    return f'<div class="hp-header-ad-frame hp-header-ad-frame--framed">{host}</div>' if framed else host

_NAVIGATION = (
    ("Новости", "/news"), ("Статьи", "/articles"), ("Люди", "/people"),
    ("КВН", "/kvn"), ("Команды", "/teams"), ("Шоу", "/shows"),
    ("География", "/city"), ("Квизы", "/quizzes"), ("Контакты", "/contacts"),
)

_FOOTER = (
    ("Поддержать проект", "/support"), ("Контакты", "/contacts"),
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
        if not path or path.startswith("//") or "?" in path or "#" in path or path in paths or is_removed_path(path):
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


def render_native_design(body, path="/", *, section_links=(), include_header_ad=True):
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
    logo = '<img src="/design-p4/logo.svg" width="307" height="44" alt="Humorpedia">'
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
        render_header_ad_host(framed=True) if include_header_ad else "",
        '<div id="hp-native-content" class="hp-native-frame hp-native-content" tabindex="-1">',
        body,
        '</div><footer class="hp-native-footer">',
        '<p>Энциклопедия нашего юмора</p>',
        '<a href="/" aria-label="Humorpedia — на главную">Humorpedia</a>',
        f'<nav aria-label="Информация">{_links(_FOOTER)}</nav></footer>',
    ))


def render_home_design(body, *, section_links=()):
    """Общий каркас P4; details сохраняет доступное меню без JavaScript."""
    navigation = _links((*_NAVIGATION, *section_links))
    logo = '<span class="hp-p4-logo"><img src="/design-p4/logo.svg" width="307" height="44" alt="Humorpedia — энциклопедия юмора"></span>'
    return ''.join((
        '<a class="hp-p4-skip" href="#hp-p4-main">Перейти к содержанию</a>',
        '<header class="sticky top-0 z-50 border-b hp-p4-header"><div>',
        '<div class="flex items-center justify-between hp-p4-header-row">',
        f'<a href="/" aria-label="Humorpedia — на главную" class="flex items-center gap-2">{logo}</a>',
        f'<nav class="hp-p4-global-nav" aria-label="Разделы сайта">{navigation}</nav>',
        '<div class="flex items-center hp-p4-header-actions">',
        '<div class="relative hp-p4-header-search"><div class="relative">',
        '<form class="hp-p4-search-form" role="search" action="/search" method="get">',
        '<div class="hp-p4-search-input"><input type="search" name="q" aria-label="Поиск по энциклопедии" placeholder="Поиск по энциклопедии" minlength="2" maxlength="200"></div>',
        '<button class="hp-p4-search-submit" type="submit" aria-label="Найти"><img src="/design-p4/search-mark.svg" alt="" width="21" height="24"></button></form></div></div>',
        '<button type="button" class="hp-p4-theme hp-native-home-theme" aria-label="Переключить тему">',
        '<svg class="hp-native-moon" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M20.985 12.486a9 9 0 1 1-9.473-9.472c.405-.022.617.46.402.803a6.25 6.25 0 0 0 8.268 8.268c.344-.215.825-.004.803.401"/></svg>',
        '<svg class="hp-native-sun" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"/></svg></button>',
        '<details class="hp-native-home-menu"><summary class="hp-p4-mobile-menu" aria-label="Разделы сайта">',
        '<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg></summary>',
        f'<nav class="hp-p4-global-nav hp-p4-global-nav--open" aria-label="Разделы сайта">{navigation}</nav></details>',
        '</div></div></div></header>',
        f'<div class="hp-p4-body"><main id="hp-p4-main" class="hp-p4-content public-content" tabindex="-1">{body}</main></div>',
        '<footer class="hp-p4-footer">',
        f'<a href="/" aria-label="На главную">{logo}</a><p>Энциклопедия нашего юмора</p>',
        f'<nav aria-label="Информация">{_links(_FOOTER)}</nav></footer>',
    ))
