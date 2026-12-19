from dataclasses import replace
from html.parser import HTMLParser

import pytest
from services.page_metadata import build_page_metadata
from services.public_html import HtmlPage,TextBlock

TEMPLATE='<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Old</title><meta name="description" content="old"><meta property="og:title" content="old"><link rel="canonical" href="/old"><script src="/config.js"></script><script type="module" src="/assets/main.js"></script><link rel="stylesheet" href="/assets/main.css"></head><body><div id="root"></div><script nomodule src="/assets/legacy.js"></script></body></html>'

def page():
    metadata=build_page_metadata("people",{"title":"Альфа","slug":"alpha","status":"published"},site_origin="https://humorpedia.ru",indexing_enabled=False,default_image_url="/media/pilot-share.png")
    return HtmlPage(metadata,"Альфа",(TextBlock("",'</script><script>danger()</script>',"section-0"),),(),(),"/people/alpha",())

def test_shell_has_one_root_and_preserves_assets():
    from services.html_react_shell import render_react_shell
    html=render_react_shell(page(),TEMPLATE)
    assert html.count('id="root"')==1 and html.count("<title>")==1
    assert html.count('rel="canonical"')==1 and html.count('property="og:title"')==1
    assert '<html lang="ru">' in html
    assert 'id="root" hidden' in html and 'aria-hidden="true"' in html
    assert html.index('id="html-pilot-fallback"')<html.index('id="root"')
    assert 'data-path="/people/alpha"' in html
    for url in ("/config.js","/assets/main.js","/assets/main.css","/assets/legacy.js"):assert url in html
    assert '<script>danger()' not in html and '&lt;/script&gt;' in html
    assert 'name="viewport"' in html and html.count('charset="utf-8"')==1
    assert 'as="font"' not in html


@pytest.mark.parametrize("query", ["", "?design=classic", "?design=off"])
def test_native_page_exposes_the_design_shell_and_works_without_react(query):
    from services.html_react_shell import render_react_shell
    html = render_react_shell(replace(page(), requested_path="/people/alpha" + query), TEMPLATE)
    assert 'class="hp-p4 hp-native"' in html
    assert 'src="/design-p4/logo.svg"' in html
    assert 'action="/search"' in html and 'name="q"' in html
    assert 'href="/news"' in html and 'href="/people"' in html
    assert '<h1>Альфа</h1>' in html and 'href="/policy"' in html


def test_native_menu_renders_the_section_once_for_each_viewport_and_escapes_label():
    from services.html_react_shell import render_react_shell

    html = render_react_shell(page(), TEMPLATE, section_links=(("Афиша <КВН> & новости", "/afisha"),))
    assert html.count('<a href="/afisha">Афиша &lt;КВН&gt; &amp; новости</a>') == 2
    assert 'href="/news"' in html


def test_native_header_banner_precedes_the_full_content_frame():
    from services.html_react_shell import render_react_shell

    html = render_react_shell(page(), TEMPLATE)
    assert html.count('data-hp-header-ad-host') == 1
    assert 'class="hp-header-ad-frame hp-header-ad-frame--framed"' in html
    assert 'class="hp-header-ad-host"' in html
    assert 'hp-header-ad-host--pending' not in html
    assert html.index('</header>') < html.index('data-hp-header-ad-host') < html.index('id="hp-native-content"')
    assert 'adfinity_block_20909' not in html and 'adfinity_block_20911' not in html


def test_native_home_banner_follows_catalogs_before_home_content():
    from models.homepage import HomepageSettings
    from services.html_react_shell import render_react_shell

    settings = HomepageSettings().model_dump()
    settings['links'] = [{'label': 'Люди', 'path': '/people'}]
    data = {'settings': settings, 'random': [], 'poll': None, 'news': [], 'articles': [], 'seasons': [], 'recent_updates': []}
    html = render_react_shell(replace(page(), requested_path='/', home_data=data), TEMPLATE)
    assert html.count('data-hp-header-ad-host') == 1
    catalogs = html.index('aria-label="Каталоги"')
    banner = html.index('data-hp-header-ad-host')
    assert catalogs < html.index('</nav>', catalogs) < banner < html.index('hp-p4-home-grid', banner)


def test_native_error_retains_status_metadata_and_styles_without_running_react():
    from services.html_react_shell import render_native_error
    html = render_native_error(503, TEMPLATE)
    assert 'class="hp-p4 hp-native"' in html
    assert 'name="robots" content="noindex,follow"' in html
    assert '<h1>Страница недоступна</h1>' in html
    assert 'href="/assets/main.css"' in html
    assert '<script type="module"' not in html
    assert 'data-hp-header-ad-host' not in html


def test_native_logos_reserve_the_svg_ratio_before_image_loading():
    from services.public_design_shell import render_home_design, render_native_design

    class Images(HTMLParser):
        def __init__(self, html):
            super().__init__()
            self.logos = []
            self.feed(html)

        def handle_starttag(self, tag, attrs):
            values = dict(attrs)
            if tag == 'img' and values.get('src') == '/design-p4/logo.svg':
                self.logos.append(values)

    for render, count in ((render_home_design, 2), (render_native_design, 1)):
        images = Images(render('<main>Текст</main>')).logos
        assert len(images) == count
        for image in images:
            assert (image['width'], image['height']) == ('307', '44')

@pytest.mark.parametrize("template",[TEMPLATE.replace('<div id="root"></div>',''),TEMPLATE.replace('<div id="root"></div>','<div id="root">old</div>'),TEMPLATE.replace('</body>','<div id="root"></div></body>')])
def test_invalid_shell_is_rejected(template):
    from services.html_react_shell import render_react_shell
    with pytest.raises(ValueError):render_react_shell(page(),template)
