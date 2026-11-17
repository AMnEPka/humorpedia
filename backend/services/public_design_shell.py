"""Accessible public navigation and search for the server-rendered document."""
from html import escape
from urllib.parse import parse_qs, urlsplit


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


def _links(pages, current=""):
    def make_link(label, path):
        active = ' aria-current="page"' if current == path else ""
        return f'<a href="{path}"{active}>{label}</a>'

    return "".join(make_link(label, path) for label, path in pages)


def _query_parameters(path):
    try:
        return parse_qs(urlsplit(path).query, max_num_fields=50)
    except ValueError:
        return {}


def uses_native_design(path):
    return _query_parameters(path).get("design", [""])[0] not in {"classic", "off"}


def render_native_design(body, path="/"):
    current = urlsplit(path).path
    if current.startswith("/kvn/teams"):
        current = "/teams"
    else:
        current = "/" + current.strip("/").split("/", 1)[0]
    query = escape(_query_parameters(path).get("q", [""])[0][:200], quote=True) if current == "/search" else ""
    navigation = _links(_NAVIGATION, current)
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
