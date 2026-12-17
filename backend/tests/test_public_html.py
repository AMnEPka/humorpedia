import asyncio
import copy
from unittest.mock import AsyncMock
from html.parser import HTMLParser
import pytest
from fastapi import HTTPException

OPTIONS = dict(site_origin="https://humorpedia.ru", indexing_enabled=True, default_image_url="/media/pilot-share.png")

def module(kind, **data):
    return {"type": kind, "data": data}

async def load(monkeypatch, document, kind="people"):
    from services import public_html
    read = AsyncMock(return_value=document)
    monkeypatch.setattr(public_html, "get_by_id_or_slug", read)
    monkeypatch.setattr(public_html.LinkResolver, "resolve_document", AsyncMock(side_effect=lambda d: d))
    monkeypatch.setattr(public_html, "decorate_document", AsyncMock(side_effect=lambda d: d))
    page = await public_html.load_html_page(kind, document["slug"], **OPTIONS)
    assert read.call_args.kwargs == {"increment_views": False, "editor": False}
    return page


@pytest.mark.parametrize("kind,status,expected", [
    ("articles", "published", True), ("articles", "draft", False), ("news", "published", False),
])
def test_article_table_reading_scope_only_wraps_published_article_rich_tables(monkeypatch, kind, status, expected):
    from services import public_html
    table = '<table><tr><td rowspan="2">Первая</td><td>19</td></tr><tr><td>20</td></tr></table>'
    page = asyncio.run(load(monkeypatch, {"slug": "table-scope", "title": "Таблица", "status": status,
                                        "content": table}, kind))
    rendered = public_html.render_html_page(page)
    assert ('class="hp-article-tables"' in rendered) is expected
    assert 'rowspan="2"' in rendered
    assert '>19</td>' in rendered
    assert '>20</td>' in rendered
    assert 'hp-native-table' in rendered


def test_article_table_scope_does_not_change_generated_widget_tables(monkeypatch):
    from services import public_html
    page = asyncio.run(load(monkeypatch, {"slug": "widget-table", "title": "Таблица", "status": "published",
                                        "modules": [module("table", headers=["Поле", "Значение"], rows=[["А", "1"]])]}, "articles"))
    assert 'class="hp-article-tables"' not in public_html.render_html_page(page)


@pytest.mark.parametrize("kind", ["articles", "news", "cities", "kvn", "quizzes"])
def test_document_tags_have_one_native_disclosure_without_system_duplicates(monkeypatch, kind):
    async def check():
        from services.public_html import render_html_page
        tags = [f"Тег {index}" for index in range(1, 10)]
        page = await load(monkeypatch, {
            "slug": "native-tags", "title": "Теги", "tags": tags,
            "modules": [module("tags_cloud"), module("tags_cloud")],
        }, kind)
        assert [block.tags for block in page.blocks if block.tags] == [tuple(tags)]
        html = render_html_page(page)
        assert html.count('<details class="hp-native-tags-more"') == 1
        assert html.count('<summary>') == 1
        assert "Все теги" in html and "Свернуть теги" in html
    asyncio.run(check())


@pytest.mark.parametrize("kind", ["people", "teams", "shows"])
@pytest.mark.parametrize("visibility", [None, True, False])
def test_profile_native_tags_follow_the_visible_system_module(monkeypatch, kind, visibility):
    async def check():
        modules = [] if visibility is None else [{**module("tags_cloud"), "visible": visibility}]
        page = await load(monkeypatch, {"slug": "tags", "title": "Теги", "tags": ["Документ"], "modules": modules}, kind)
        assert [block.tags for block in page.blocks if block.tags] == ([("Документ",)] if visibility is True else [])
    asyncio.run(check())


@pytest.mark.parametrize("count", [3, 4, 7, 8])
def test_native_tag_disclosure_is_absent_or_mobile_only_for_short_lists(monkeypatch, count):
    async def check():
        from services.public_html import render_html_page
        page = await load(monkeypatch, {"slug": "tags", "title": "Теги", "tags": [str(index) for index in range(count)]}, "articles")
        html = render_html_page(page)
        assert ("<summary>" in html) is (count > 3)
        assert ('class="hp-native-tags-more hp-native-tags-more--mobile"' in html) is (3 < count <= 7)
    asyncio.run(check())


def test_authored_native_tag_blocks_preserve_order_visibility_and_safe_react_hrefs(monkeypatch):
    async def check():
        from services.public_html import render_html_page
        tag = "КВН / Ё?!'()* <script> &"
        page = await load(monkeypatch, {"slug": "tags", "title": "Теги", "modules": [
            {**module("tags", title="Второй", tags=["Второй тег"]), "order": 2},
            {**module("tags", title="Первый", tags=[tag]), "order": 1},
            {**module("tags", tags=["HIDDEN_SECRET"]), "visible": False},
        ]}, "articles")
        assert [block.heading for block in page.blocks if block.tags] == ["Первый", "Второй"]
        assert "tags" not in page.unsupported_types
        html = render_html_page(page)
        # Как encodeURIComponent: сохраняем ! ' ( ) * и кодируем тег одним сегментом пути.
        expected = "/tags/%D0%9A%D0%92%D0%9D%20%2F%20%D0%81%3F!&#x27;()*%20%3Cscript%3E%20%26"
        assert f'href="{expected}"' in html
        assert "&lt;script&gt;" in html and "<script>" not in html
        assert "HIDDEN_SECRET" not in html
    asyncio.run(check())


def test_native_quiz_keeps_authored_tags_while_hiding_questions(monkeypatch):
    async def check():
        from services.public_html import render_html_page
        page = await load(monkeypatch, {"slug": "quiz-tags", "title": "Теги", "modules": [
            module("tags", tags=["Авторский"]), module("quiz_questions", questions=[{"question": "SECRET"}]),
        ]}, "quizzes")
        html = render_html_page(page)
        assert '<a href="/tags/%D0%90%D0%B2%D1%82%D0%BE%D1%80%D1%81%D0%BA%D0%B8%D0%B9"' in html
        assert "SECRET" not in html
    asyncio.run(check())

def test_reader_is_anonymous_and_never_enqueues_views(monkeypatch):
    async def check():
        document = {"slug": "alpha", "title": "Альфа", "status": "draft", "modules": [module("text_block", content="<p>Текст</p>")]}
        before = copy.deepcopy(document)
        page = await load(monkeypatch, document)
        assert document == before
        assert page.metadata.robots == "noindex,follow"
        assert page.blocks[0].body_text == "Текст"
    asyncio.run(check())

def test_module_visibility_order_and_article_fallback(monkeypatch):
    async def check():
        first = module("text_block", title="Начало", content="<p>А</p>")
        first["order"] = 1
        second = module("quote", text="<b>Цитата</b>", author="Автор")
        second["order"] = 1
        hidden = module("text_block", content="SECRET")
        hidden["visible"] = False
        sidebar = module("facts_table", content="SIDE")
        timeline = module("timeline", title="История", events=[{"year": "2020", "title": "Старт", "description": "<p>Событие</p>"}])
        timeline["order"] = 2
        page = await load(monkeypatch, {"slug": "a", "title": "А", "modules": [timeline, first, second, hidden, sidebar]})
        body = " ".join(b.heading + " " + b.body_text for b in page.blocks)
        assert body.index("Начало") < body.index("Цитата") < body.index("История")
        assert "<b>Цитата</b>" in body
        assert "2020" in body and "Событие" in body
        assert "SECRET" not in body and "SIDE" not in body
        cover = module("image", url="/a.png")
        for modules, expected in [([], True), ([hidden], False), ([cover], True), ([cover, hidden], False),
                                  ([hidden, cover], False), ([module("text_block", content="Main")], False)]:
            page = await load(monkeypatch, {"slug": "a", "title": "А", "modules": modules, "content": "<p>Legacy text</p>"}, "articles")
            body = " ".join(b.body_text for b in page.blocks)
            assert ("Legacy text" in body) is expected
            assert "SECRET" not in body
    asyncio.run(check())

def test_semantic_html_head_text_and_escaping(monkeypatch):
    async def check():
        from services.public_html import render_html_page
        document = {"slug": "a", "title": 'А <b>Б</b> "Ё"', "status": "published",
                    "foreign_agent": True, "foreign_agent_notice": True,
                    "foreign_agent_notices": [{"marker": "*", "text": "Пометка"}],
                    "seo": {"meta_description": 'Описание "x"><script>alert(1)</script>'},
                    "modules": [module("text_block", content='<p>Текст &amp; <a href="/people/b">ссылка</a></p><script>SECRET</script><style>STYLE</style><iframe><a href="/bad">BAD</a></iframe><a href="javascript:alert(1)" onclick="bad()">bad link</a>')]}
        page = await load(monkeypatch, document)
        html = render_html_page(page)
        assert html.count("<title>") == 1 and html.count('rel="canonical"') == 1
        for key in ["og:title", "og:description", "og:url", "og:image", "og:image:alt", "og:type", "og:locale"]:
            assert html.count(f'property="{key}"') == 1
        assert '<html lang="ru"' in html and '<h1>А &lt;b&gt;Б&lt;/b&gt; &quot;Ё&quot;*' in html
        assert '<script>' not in html and "onclick=" not in html and 'href="javascript:' not in html
        assert "SECRET" not in html and "STYLE" not in html and "BAD" not in html
        assert '<a href="/people/b">ссылка</a>' in html
        assert '* — признан в РФ иностранным агентом.' in html
        assert '* — Пометка.' not in html
        assert '&lt;script&gt;' in html
    asyncio.run(check())

@pytest.mark.parametrize("status", ["private", "unknown", "archived"])
def test_pilot_rejects_non_public_status_before_enrichment(monkeypatch, status):
    async def check():
        with pytest.raises(HTTPException) as error:
            await load(monkeypatch, {"slug": "private", "title": "SECRET", "status": status})
        assert error.value.status_code == 404
        from services import public_html
        assert public_html.LinkResolver.resolve_document.await_count == 0
        assert public_html.decorate_document.await_count == 0
    asyncio.run(check())

def test_person_legacy_text_timeline_and_anchors(monkeypatch):
    async def check():
        from services.public_html import render_html_page
        page=await load(monkeypatch,{"slug":"a","title":"А","modules":[
            module("facts_table",content="SIDE"),
            module("text_block",title="Раздел",content=r'<p>Строка\n<\/p><p>Вторая</p>'),
            module("timeline",period="1990–2020",content_html="<p>Legacy timeline</p>"),
            module("text",content=r'<p>Legacy \"text\"</p>'),
            module("timeline",title="События",events=[{"year":"2020","description":"A &amp; B"}]),
        ]})
        html=render_html_page(page)
        assert 'id="section-0"' in html and 'id="timeline-1"' in html and 'id="text-2"' in html
        assert 'id="timeline-3-event-0"' in html
        body=" ".join(b.heading+" "+b.body_text for b in page.blocks)
        assert "Строка Вторая" in body and 'Legacy "text"' in body
        assert "Хронология" in body and "1990–2020" in body and "Legacy timeline" in body
        assert "A &amp; B" in body
    asyncio.run(check())

def test_article_explicit_anchor_and_notice(monkeypatch):
    async def check():
        from services.public_html import render_html_page
        document={"slug":"a","title":"Статья","foreign_agent_notice":True,"modules":[
            module("text_block",title="Раздел Ё",anchor_id='anchor"><script>',content='<p>Текст <a href="#second">далее</a></p>'),
            module("text_block",title="Другой Раздел",content="<p>Продолжение</p>"),
            module("text_block",collapsed=True,content="<p>Детали</p>"),
            module("text",content="ARTICLE_UNSUPPORTED"),
        ]}
        page=await load(monkeypatch,document,"articles")
        html=render_html_page(page)
        assert 'id="anchor&quot;&gt;&lt;script&gt;"' in html and '<script>' not in html
        assert 'id="другой-раздел"' in html and "Подробнее" in html
        assert '<a href="#second">далее</a>' in html
        assert "ARTICLE_UNSUPPORTED" not in html and page.unsupported_types==("text",)
        assert html.count("признан в РФ иностранным агентом")==1
    asyncio.run(check())

def test_person_rich_text_normalization():
    from services.html_text import normalize_person_rich_text
    assert normalize_person_rich_text(r'\<p\>A\nB\r\nC \"цитата\"<\/p\>')=='<p>A\nB\nC "цитата"</p>'


def test_public_table_projection_keeps_cells_and_links_as_escaped_semantics(monkeypatch):
    async def check():
        from services.public_html import render_html_page
        page = await load(monkeypatch, {"slug": "table", "title": "Table", "status": "published", "modules": [
            module("table", headers=["Name", "Score"], rows=[["<a href='/kvn/teams/one'>One</a>", "<b>9</b>"]])
        ]}, "news")
        rendered = render_html_page(page)
        assert "<table>" in rendered and "<th>Name</th>" in rendered
        assert '<td><a href="/kvn/teams/one">One</a></td>' in rendered and "<td><b>9</b></td>" in rendered
        assert '<a href="/kvn/teams/one">One</a>' in rendered
    asyncio.run(check())


def test_quiz_fallback_exposes_intro_and_count_without_premature_answers(monkeypatch):
    async def check():
        from services.public_html import render_html_page
        page = await load(monkeypatch, {"slug": "quiz", "title": "Quiz", "status": "published",
            "description": "<p>Public intro</p>", "questions": [{"text": "Question", "answer": "SECRET answer", "explanation": "SECRET explanation"}],
            "modules": [module("quiz_questions", questions=[{"text": "Module question", "answer": "SECRET module"}]), module("text_block", content="Public extra intro")]
        }, "quizzes")
        rendered = render_html_page(page)
        assert "Public intro" in rendered and "Public extra intro" in rendered
        assert "Количество вопросов: 1" in rendered
        assert "SECRET" not in rendered and "Module question" not in rendered
    asyncio.run(check())


def test_authored_rich_tables_and_inline_anchors_survive_without_active_html(monkeypatch):
    async def check():
        from services.public_html import render_html_page
        content = '<h3 id="results">Results</h3><table><thead><tr><th rowspan="2">Team</th><th colspan="2">Score</th></tr></thead><tbody><tr><td><a href="/kvn/teams/one">One</a></td><td>5</td><td>6</td></tr></tbody></table><script>SECRET</script><img src=x onerror=alert(1)>'
        page = await load(monkeypatch, {"slug":"rich", "title":"Rich", "status":"published", "modules":[module("text_block", content=content)]}, "articles")
        rendered = render_html_page(page)
        assert '<h3 id="results">Results</h3>' in rendered
        assert '<table><thead>' in rendered and '<tbody>' in rendered
        assert 'rowspan="2"' in rendered and 'colspan="2"' in rendered
        assert '<td><a href="/kvn/teams/one">One</a></td>' in rendered
        assert 'SECRET' not in rendered and 'onerror' not in rendered
    asyncio.run(check())


def test_canonical_season_projection_keeps_contests_notes_dates_winners_and_extras(monkeypatch):
    async def check():
        from services.public_html import render_html_page
        season = {"intro_html":"<p>Season intro</p>", "additional_notes":"Season notes", "winners":[{"name":"Champion", "slug":"champion"}],
            "extra_sections":[{"title":"Extra", "content":"<p>Extra text</p>"}, {"title":"Actual", "html":"<p>Actual extra HTML</p>"}], "stages":[{"name":"Stage", "notes":"Stage note", "comment":"Actual stage comment", "additional_notes":"Stage extra", "additional_teams":["Additional team"], "games":[{
            "name":"Game", "date":"2011-02-13", "notes":"Game note", "contests":["Greeting", "Triathlon"], "jury":["Judge"],
            "teams":[{"team_name":"One", "team_slug":"one", "city":"City", "scores":{"Greeting":5,"Triathlon":0.9}, "total":5.9,"place":1,"passed":True}]}]}]}
        page = await load(monkeypatch, {"slug":"vl-2011", "full_path":"kvn/vl-kvn/vl-2011", "title":"Season", "season_data":season,
                                        "protocol_game_ids":[["final-1"]]}, "kvn")
        rendered = render_html_page(page)
        assert 'id="game-final-1"' in rendered
        for value in ['Greeting','Triathlon','5.9','0.9','2011-02-13','Game note','Stage note','Stage extra','Season notes','Champion','Extra text','Actual extra HTML','Actual stage comment','Judge','City']:
            assert value in rendered, value
        assert '<a href="/kvn/teams/one">One</a>' in rendered
    asyncio.run(check())


@pytest.mark.parametrize("season_data", [{}, {"intro_html": "<p>Canonical intro</p>"}])
def test_canonical_season_excludes_archived_modules_before_public_enrichment(monkeypatch, season_data):
    async def check():
        from types import SimpleNamespace
        from services import foreign_agent_notices, public_html
        document = {"slug": "vl-2002", "full_path": "kvn/vl-kvn/vl-2002", "title": "Season", "status": "published",
            "season_data": season_data, "modules": [
                module("image", url="/media/ARCHIVE_ONLY_SECRET.jpg"),
                module("text_block", content='<p>ARCHIVE_ONLY_SECRET_TEXT</p><a href="/people/archived" data-foreign-agent-notice="ARCHIVE_ONLY_NOTICE" data-foreign-agent-marker="!">Archived person</a>'),
                module("table", headers=["ARCHIVE_ONLY_HEADER"], rows=[["ARCHIVE_ONLY_TABLE"]])
            ]}
        before = copy.deepcopy(document)
        enriched = []
        async def resolve(projected):
            enriched.append(copy.deepcopy(projected))
            return projected
        monkeypatch.setattr(public_html.LinkResolver, "resolve_document", AsyncMock(side_effect=resolve))
        cursor = SimpleNamespace(to_list=AsyncMock(return_value=[]))
        database = SimpleNamespace(people=SimpleNamespace(find=lambda *args: cursor))
        monkeypatch.setattr(foreign_agent_notices, "get_db", AsyncMock(return_value=database))
        decorate = AsyncMock(wraps=foreign_agent_notices.decorate_document)
        monkeypatch.setattr(public_html, "decorate_document", decorate)
        page = await public_html.load_html_page("kvn", document["slug"], document=document, **OPTIONS)
        rendered = public_html.render_html_page(page)
        assert "ARCHIVE_ONLY" not in rendered
        assert page.notices == ()
        assert page.metadata.image_url == "https://humorpedia.ru/media/pilot-share.png"
        assert enriched[0].get("modules") == []
        assert decorate.await_count == 1
        if season_data:
            assert "Canonical intro" in rendered
        assert document == before
    asyncio.run(check())


@pytest.mark.parametrize("hosts,host,expected,excluded", [
    (["First host", "Second host"], "Unused host", "First host, Second host", "Unused host"),
    ([], "Legacy host", "Legacy host", "Unused host"),
])
def test_canonical_season_summary_and_roster_use_structured_data(monkeypatch, hosts, host, expected, excluded):
    async def check():
        from services.public_html import render_html_page
        season = {"season_number": 41, "year": 2002, "hosts": hosts, "host": host, "editors": ["First editor", "Second editor"],
            "all_teams": [{"name": "Roster name", "slug": "roster-one", "city": "Roster city"},
                {"team_name": "Alternate name", "team_slug": "roster-two", "city": "Second city"},
                {"title": "Title name", "city": "Third city"}, "legacy-team"],
            "stages": [{"name": "Stage", "games": [{"name": "Game"}]}]}
        document = {"slug": "vl-2002", "full_path": "kvn/vl-kvn/vl-2002", "title": "Season", "season_data": season}
        before = copy.deepcopy(document)
        page = await load(monkeypatch, document, "kvn")
        rendered = render_html_page(page)
        for value in ["Сводка сезона", "Сезон", "41", "Год", "2002", "Количество команд", "Количество игр", expected,
                      "First editor, Second editor", "Roster name", "Roster city", "Alternate name", "Second city", "Title name", "Third city"]:
            assert value in rendered, value
        assert excluded not in rendered
        roster = next(block for block in page.blocks if block.heading == "Команды-участники")
        assert len(roster.table) == 5
        assert tuple(map(str, roster.table[0])) == ("Команда", "Город")
        assert '<a href="/kvn/teams/roster-one">Roster name</a>' in rendered
        assert '<a href="/kvn/teams/roster-two">Alternate name</a>' in rendered
        assert '<a href="/kvn/teams/legacy-team">legacy-team</a>' in rendered
        assert document == before
    asyncio.run(check())


@pytest.mark.parametrize("facts", [
    {"Сезон": "10", "Редакторы": '<a href="/people/editor">Editorial editor</a><br>Second editor', "": "EMPTY_KEY_SECRET", "Empty": "  ", "Safe": '<b>Safe fact</b><script>ACTIVE_SECRET</script>'},
    {"Empty": "  "},
])
def test_canonical_season_editorial_facts_take_priority_over_derived_infobox(monkeypatch, facts):
    async def check():
        from services.public_html import render_html_page
        document = {"slug":"pl-2012", "full_path":"kvn/premier-liga/pl-2012", "title":"Season", "facts":facts,
            "season_data":{"season_number":999, "year":2012, "hosts":["DERIVED_HOST_SECRET"], "editors":["DERIVED_EDITOR_SECRET"], "intro_html":"<p>Canonical intro</p>"}}
        before = copy.deepcopy(document)
        page = await load(monkeypatch, document, "kvn")
        rendered = render_html_page(page)
        assert "DERIVED_HOST_SECRET" not in rendered and "DERIVED_EDITOR_SECRET" not in rendered
        assert "999" not in rendered
        assert "2012" in rendered and "Canonical intro" in rendered
        if "Сезон" in facts:
            summary = next(block for block in page.blocks if block.heading == "Сводка сезона")
            assert ('Сезон', '10') in summary.table
            assert '<a href="/people/editor">Editorial editor</a><br>Second editor' in rendered
            assert '<b>Safe fact</b>' in rendered
        assert "EMPTY_KEY_SECRET" not in rendered and "ACTIVE_SECRET" not in rendered
        assert document == before
    asyncio.run(check())


@pytest.mark.parametrize("intro", ["", "<p>Canonical intro</p>"])
def test_canonical_season_intro_has_no_description_fallback(monkeypatch, intro):
    async def check():
        from services.public_html import render_html_page
        document = {"slug":"vl-2002", "full_path":"kvn/vl-kvn/vl-2002", "title":"Season",
            "description":"TOP_DESCRIPTION_SECRET", "intro_text":"TOP_INTRO_SECRET", "excerpt":"Excerpt metadata",
            "season_data":{"intro_html":intro, "description":"SEASON_DESCRIPTION_SECRET", "season_number":None}}
        page = await load(monkeypatch, document, "kvn")
        rendered = render_html_page(page)
        assert "SEASON_DESCRIPTION_SECRET" not in rendered
        assert "TOP_DESCRIPTION_SECRET" not in rendered and "TOP_INTRO_SECRET" not in rendered
        assert not any(block.body_text == "Excerpt metadata" for block in page.blocks)
        if intro: assert "Canonical intro" in rendered
    asyncio.run(check())


@pytest.mark.parametrize("additional_teams", [[], ["Additional team"]])
def test_stage_comment_and_additional_notes_are_literal_text_with_react_guard(monkeypatch, additional_teams):
    async def check():
        from html import escape
        from services.public_html import render_html_page
        comment = 'Literal comment <a href="kvn/kvn-dobor.'
        additional = '</p> </div> <p>[[$yandexAds_adder? literal additional'
        document = {"slug":"pl-2004", "full_path":"kvn/premier-liga/pl-2004", "title":"Season", "season_data":{"stages":[{
            "name":"Stage", "comment":comment, "additional_teams":additional_teams, "additional_notes":additional,
            "notes":'<p>Rich stage note <a href="/kvn/teams/one">One</a></p>'}]}}
        before = copy.deepcopy(document)
        page = await load(monkeypatch, document, "kvn")
        rendered = render_html_page(page)
        assert escape(comment) in rendered
        assert '<a href="/kvn/teams/one">One</a>' in rendered
        assert (escape(additional) in rendered) == bool(additional_teams)
        assert document == before
    asyncio.run(check())


@pytest.mark.parametrize("raw,slug,current,expected", [
    ("Dream Team (Донецк<br />Екатеринбург)", "dream", "", "Dream Team"),
    ("<div>Команда</div> (Город)", "html", "", "Команда"),
    ('НГУ («В джазе только девушки»)', "quoted", "", 'НГУ («В джазе только девушки»)'),
    ('Name ("quoted")', "double", "", 'Name ("quoted")'),
    ("Name ('quoted')", "single", "", "Name ('quoted')"),
    ("Name (Nested (City))", "nested", "", "Name (Nested (City))"),
    ("A &amp; B (City)", "entity", "", "A &amp; B"),
    ("<b></b>", "fallback", "<b>Current name</b> (City)", "Current name"),
    ("", "fallback", "<div>Current name</div> (City)", "Current name"),
    ("", "only-slug", "", "only-slug"),
    ("<b>No link</b> (City)", None, "", "No link"),
    ("", None, "", ""),
])
def test_game_team_labels_match_react_without_changing_roster_winners_or_scores(monkeypatch, raw, slug, current, expected):
    async def check():
        from html import escape
        document = {"slug":"vl-1993", "full_path":"kvn/vl-kvn/vl-1993", "title":"Season",
            "team_data":{slug:{"name":current}} if slug else {}, "season_data":{
                "all_teams":[{"name":"Roster (City)", "slug":"roster", "city":"Roster city"}],
                "winners":[{"name":"Winner (City)", "slug":"winner", "city":"Winner city"}],
                "stages":[{"name":"Stage", "games":[{"name":"Game", "contests":["Greeting", "Triathlon"], "teams":[{
                    "team_name":raw, "team_slug":slug, "city":"Game city", "place":1,
                    "scores":{"Greeting":5.25,"Triathlon":6.5}, "total":11.75,"passed":True}]}]}]}}
        before = copy.deepcopy(document)
        page = await load(monkeypatch, document, "kvn")
        results = next(block for block in page.blocks if block.heading == "Результаты")
        row = tuple(map(str, results.table[1]))
        label = '<a href="/kvn/teams/' + slug + '">' + escape(expected) + '</a>' if slug else escape(expected)
        assert row[1] == label
        assert row[:1] + row[2:] == ("1", "Game city", "5.25", "6.5", "11.75", "Проходит дальше")
        roster = next(block for block in page.blocks if block.heading == "Команды-участники")
        assert str(roster.table[1][0]) == '<a href="/kvn/teams/roster">Roster (City)</a>'
        winner = next(block for block in page.blocks if block.heading == "Победители")
        assert '<a href="/kvn/teams/winner">Winner (City)</a>' in str(winner.body_html)
        assert document == before
    asyncio.run(check())


@pytest.mark.parametrize("score,expected_score", [(2.125,"2,13"), (2.625,"2,63"), (8.5,"8,5"), (10,"10"), (0,"0"), (None,""), ("manual","manual"), (0.9999,"1,")])
def test_team_participations_replace_only_legacy_games_with_public_dto(monkeypatch, score, expected_score):
    async def check():
        from html import escape
        from types import SimpleNamespace
        from routes import competitions
        from services import public_html
        from utils.database import get_db
        database = SimpleNamespace()
        document = {"_id":"actual-team-id", "id":"different-business-id", "slug":"one", "title":"Current team", "status":"published", "show_id":"show-id", "modules":[
            module("text_block", title=" Список игр команды за 2022 год ", content="<table><tr><td>LEGACY_GAMES_SECRET</td></tr></table>"),
            module("text_block", title="History", content="<p>Ordinary biography</p>")]}
        dto = {"seasons":[
            {"_id":"summary-late", "season_id":"late", "tournament_id":"league-late", "season_year":2022, "season_title":"Late season", "season_path":"kvn/late/2022",
             "name":"Historical team", "is_champion":True, "wins":2, "tournament":{"title":"Late league", "page_path":"kvn/late", "order":20}, "games":[
                {"stage_name":"Финал", "game_name":"Игра", "game_id":"final-1", "date":"2022-02-13T18:00:00", "place":1, "participants_count":4,"total":score,"passed":True,"is_additional":True}]},
            {"_id":"summary-early", "season_id":"early", "tournament_id":"league-early", "season_year":2021, "season_title":"Early season", "season_path":"/kvn/early/2021",
             "best_stage_code":"1/2", "tournament":{"title":"Early league", "page_path":"/kvn/early", "order":10}, "games":[]}]}
        before = copy.deepcopy((document, dto))
        async def reader(id_or_slug, games=False):
            assert id_or_slug == "actual-team-id" and games is True
            assert await get_db() is database
            return dto
        # Preserve a real signature: invoke_public_read inspects the API function.
        monkeypatch.setattr(competitions, "team_participations", reader)
        monkeypatch.setattr(public_html.LinkResolver, "resolve_document", AsyncMock(side_effect=lambda doc: doc))
        monkeypatch.setattr(public_html, "decorate_document", AsyncMock(side_effect=lambda doc: doc))
        page = await public_html.load_html_page("teams", "one", document=document, database=database, **OPTIONS)
        block = next(block for block in page.blocks if block.anchor_id == "section-participations")
        fragment = str(block.body_html)
        assert block.heading == "Телевизионные лиги КВН"
        assert fragment.index('<h3><a href="/kvn/early">Early league</a></h3>') < fragment.index('<h3><a href="/kvn/late">Late league</a></h3>')
        for target in ["/kvn/early", "/kvn/late", "/kvn/early/2021", "/kvn/late/2022"]:
            assert 'href="' + target + '"' in fragment
        assert 'id="participation-season-late"' in fragment and 'id="participation-season-early"' in fragment
        assert "2022" in fragment and "Чемпион" in fragment and "Полуфинал" in fragment
        assert "как «Historical team»" in fragment and "игр: 1, побед: 2" in fragment
        assert '<tr><th>Этап</th><th>Игра</th><th>Дата</th><th>Место</th><th>Баллы</th></tr>' in fragment
        assert '<tr><td>Финал</td><td><a href="/kvn/late/2022#game-final-1">Игра</a> прошла дальше добор</td><td>13.02.2022</td><td>1 из 4</td><td>' + escape(expected_score) + '</td></tr>' in fragment
        assert fragment.count("<table>") == 1
        rendered = public_html.render_html_page(page)
        assert "Ordinary biography" in rendered
        assert (document, dto) == before
    asyncio.run(check())


def test_kvn_team_html_groups_protocols_by_season_and_keeps_seasons_without_games(monkeypatch):
    async def check():
        from types import SimpleNamespace
        from routes import competitions
        from services import public_html

        dto = {"seasons": [
            {"season_id": "premier", "season_year": 2022, "season_title": "Premier 2022",
             "season_path": "kvn/premier/2022", "best_stage_code": "1/2",
             "tournament": {"title": "Premier <league>", "order": 2},
             "games": [{"game_name": "Second game", "game_id": "second/game", "total": 3}]},
            {"season_id": "higher", "season_year": 2022, "season_title": "Higher 2022",
             "season_path": "kvn/higher/2022", "is_champion": True,
             "tournament": {"title": "Higher league", "order": 1},
             "games": [{"game_name": "First <game>", "game_id": "first", "stage_name": "Финал",
                        "date": "2022-04-03", "place": 1, "participants_count": 4, "total": 8.5}]},
            {"season_id": "archive", "season_year": 2000, "season_title": "Archive season",
             "season_path": "kvn/archive/2000", "best_stage_code": "1/8",
             "games": []},
        ]}

        async def reader(id_or_slug, games=False):
            assert id_or_slug == "team-id" and games
            return dto

        monkeypatch.setattr(competitions, "team_participations", reader)
        monkeypatch.setattr(public_html.LinkResolver, "resolve_document", AsyncMock(side_effect=lambda doc: doc))
        monkeypatch.setattr(public_html, "decorate_document", AsyncMock(side_effect=lambda doc: doc))
        document = {"_id": "team-id", "slug": "one", "title": "Team", "status": "published"}
        page = await public_html.load_html_page("teams", "one", document=document, database=SimpleNamespace(), **OPTIONS)
        block = next(block for block in page.blocks if block.anchor_id == "section-participations")
        assert block.heading == "Игры и сезоны"
        fragment = str(block.body_html)
        assert fragment.index('id="participation-season-higher"') < fragment.index('id="participation-season-premier"')
        assert fragment.count("<details>") == 2
        assert 'aria-label="1 игра за 2022 год, Higher league"' in fragment
        assert 'aria-label="1 игра за 2022 год, Premier &lt;league&gt;"' in fragment
        assert 'href="/kvn/higher/2022#game-first">First &lt;game&gt;</a>' in fragment
        assert 'href="/kvn/premier/2022#game-second%2Fgame">Second game</a>' in fragment
        assert 'href="/kvn/archive/2000">Archive season</a>' in fragment
        assert "Нет протоколов" in fragment and "1/8 финала" in fragment
        assert "03.04.2022" in fragment and "1 из 4" in fragment and "8,5" in fragment
        rendered = public_html.render_html_page(page)
        assert all(f'id="{anchor}"' in rendered for anchor in ("results", "season-results", "section-participations"))
        assert ("First <game>", "/kvn/higher/2022#game-first") in page.links

    asyncio.run(check())


@pytest.mark.parametrize("stage_name,game_name,stage_label,game_label", [
    ("Четвертьфиналы", "Первый четвертьфинал", "1/4 финала", "Первая 1/4 финала"),
    ("Четвертьфинал", "Вторая игра 1/4 финала", "1/4 финала", "Вторая 1/4 финала"),
    ("Полуфиналы", "Второй полуфинал", "1/2 финала", "Вторая 1/2 финала"),
    ("Полуфинал", "Третья игра 1/2 финала", "1/2 финала", "Третья 1/2 финала"),
    ("1/8", "Первая игра 1/8 финала", "1/8 финала", "Первая 1/8 финала"),
    ("1/4 финала", "Первая 1/4", "1/4 финала", "Первая 1/4 финала"),
    ("Четвертьфиналы", "Четвертая 1/4", "1/4 финала", "Четвёртая 1/4 финала"),
    ("1 / 4", "Первая игра 1 / 4 финала", "1/4 финала", "Первая 1/4 финала"),
    ("Полуфинала", "Первая игра полуфинала", "1/2 финала", "Первая 1/2 финала"),
    ("Финал", "Первый финал", "Финал", "Первый финал"),
    ("Финалы", "Первый финал", "Финалы", "Первый финал"),
])
def test_kvn_season_standard_labels_do_not_rewrite_protocols_or_authored_prose(
    monkeypatch, stage_name, game_name, stage_label, game_label,
):
    async def check():
        prose = f"В тексте: {stage_name}; {game_name}."
        document = {"slug": "season", "full_path": "kvn/league/season", "title": "Сезон",
                    "protocol_game_ids": [["legacy-game"]], "season_data": {"stages": [{
                        "name": stage_name, "comment": prose, "games": [{
                            "name": game_name, "notes": [prose], "teams": [{
                                "team_name": "Команда", "place": 2, "total": 8.5,
                            }],
                        }],
                    }]}}
        before = copy.deepcopy(document)
        page = await load(monkeypatch, document, "kvn")
        assert stage_label in [block.heading for block in page.blocks]
        game = next(block for block in page.blocks if block.anchor_id == "game-legacy-game")
        assert game.heading == game_label
        assert sum(block.body_text == prose for block in page.blocks) == 2
        result = next(block for block in page.blocks if block.heading == "Результаты")
        assert result.table[1][0] == "2" and result.table[1][-2] == "8.5"
        assert document == before
    asyncio.run(check())


@pytest.mark.parametrize("name", [
    "Утешительный полуфинал", "Первая игра двухсерийного полуфинала",
    "1/8 + 1/4 финала", "Финал 1", "Четвертьфинал — переигровка",
])
def test_kvn_season_special_stage_and_game_names_are_unchanged(monkeypatch, name):
    async def check():
        page = await load(monkeypatch, {"slug": "season", "full_path": "kvn/league/season",
            "title": "Сезон", "protocol_game_ids": [["special"]], "season_data": {
                "stages": [{"name": name, "games": [{"name": name}]}],
            }}, "kvn")
        assert sum(block.heading == name for block in page.blocks) == 2
        assert next(block for block in page.blocks if block.anchor_id == "game-special").heading == name
    asyncio.run(check())


def test_native_kvn_team_places_chronology_after_intro_and_groups_history(monkeypatch):
    async def check():
        from services.public_html import render_html_page

        document = {"slug": "team", "title": "Команда", "history": "<p>История из поля карточки.</p>", "modules": [
            {"id": "intro", **module("text_block", title="", content="<p>Вступление.</p>")},
            {"id": "roster", **module("text_block", title="Состав команды", content="<p>Участники.</p>")},
            {"id": "history-start", **module("text_block", title="История команды", content="<p>Начало истории.</p>")},
            {"id": "history-table", **module("text_block", title="", content="<table><tr><td>Исторический протокол</td></tr></table>")},
            {"id": "chronology", **module("timeline", title="Хронология", items=[{"year": 1998, "title": "Дебют"}])},
            {"id": "history-tail", **module("text_block", title="", content='<h3>Следующий сезон</h3><p><a href="/kvn/season">Сезон</a>.</p>')},
            module("table", title="Отдельная статистика", headers=["Год"], rows=[["2001"]]),
            module("text_block", title="", content="<p>Примечание к отдельной статистике.</p>"),
            module("text_block", title="Сторонние проекты команды после/во время игры в КВН", content="<p>Проект.</p>"),
        ]}
        before = copy.deepcopy(document)
        page = await load(monkeypatch, document, "teams")
        assert [block.heading for block in page.blocks if block.heading and block.heading != "Факты"] == [
            "Хронология", "1998 Дебют", "Состав команды", "История команды", "Сторонние проекты", "Отдельная статистика",
        ]
        assert page.blocks[0].body_text == "Вступление."
        history = next(block for block in page.blocks if block.heading == "История команды")
        for phrase in ("История из поля карточки.", "Начало истории.", "Исторический протокол", "Следующий сезон"):
            assert phrase in history.body_html
        assert "Примечание к отдельной статистике." not in history.body_html
        html = render_html_page(page)
        assert html.count("<h2>История команды</h2>") == 1
        assert all(f'id="{anchor}"' in html for anchor in (
            "история-команды", "section-history-tail", "p4-team-history", "section-team-projects",
            "roster", "section-roster", "timeline", "p4-team-timeline-chronology", "timeline-1998",
        ))
        assert ("Сезон", "/kvn/season") in page.links
        assert document == before

    asyncio.run(check())


def test_native_kvn_team_does_not_promote_a_history_continuation_to_intro(monkeypatch):
    async def check():
        document = {"slug": "team", "title": "Команда", "description": "Краткое описание.", "modules": [
            module("text_block", title="История команды", content="<p>Начало.</p>"),
            module("text_block", title="", content="<p>Продолжение.</p>"),
            module("timeline", title="Хронология", events=[{"year": 2001, "title": "Сезон"}]),
        ]}
        page = await load(monkeypatch, document, "teams")
        assert page.blocks[0].body_text == "Краткое описание."
        assert [block.heading for block in page.blocks if block.heading and block.heading != "Факты"] == [
            "Хронология", "2001 Сезон", "История команды",
        ]
        history = next(block for block in page.blocks if block.heading == "История команды")
        assert history.body_html.count("Продолжение.") == 1

    asyncio.run(check())


def test_native_kvn_team_keeps_titled_intro_before_chronology(monkeypatch):
    async def check():
        from services.public_html import render_html_page

        document = {"slug": "team", "title": "Команда", "description": "Запасное описание.", "modules": [
            module("timeline", title="Хронология", events=[{"year": 2001, "title": "Дебют"}]),
            module("text_block", title="О команде", content="<p>Настоящее вступление.</p>"),
            module("text_block", title="", content="<p>Архивная заметка.</p>"),
        ]}
        page = await load(monkeypatch, document, "teams")
        assert [block.body_text for block in page.blocks[:4]] == [
            "Настоящее вступление.", "", "", "Архивная заметка.",
        ]
        assert page.blocks[0].anchor_id == "о-команде"
        assert page.blocks[1].heading == "Хронология"
        html = render_html_page(page)
        assert all(f'id="{anchor}"' in html for anchor in ("timeline", "history", "p4-team-history"))
        assert "<h2>История команды</h2>" not in html

    asyncio.run(check())


def test_kvn_team_labels_preserve_achievements_and_do_not_change_show_teams():
    from services.public_html_participations import render_kvn_team_seasons, render_team_participations
    dto = {"seasons": [{
        "season_id": "season", "season_year": 2022, "season_title": "Сезон",
        "season_path": "kvn/league/2022", "best_stage_code": "1/2",
        "tournament": {"title": "Лига"}, "games": [{
            "stage_name": "Четвертьфиналы", "game_name": "Первый четвертьфинал",
            "game_id": "quarter/game", "date": "2022-04-03", "place": 2,
            "participants_count": 4, "total": 8.5,
        }],
    }]}
    before = copy.deepcopy(dto)
    fragment = render_kvn_team_seasons(dto, "Команда")
    assert "<td>1/2 финала</td>" in fragment
    assert '<td>1/4 финала</td><td><a href="/kvn/league/2022#game-quarter%2Fgame">Первая 1/4 финала</a>' in fragment
    assert "03.04.2022" in fragment and "2 из 4" in fragment and "8,5" in fragment
    show_fragment = render_team_participations(dto, "Команда шоу")
    assert "Полуфинал" in show_fragment and "<td>Четвертьфиналы</td>" in show_fragment
    assert '>Первый четвертьфинал</a>' in show_fragment
    assert dto == before
    dto["seasons"][0]["best_stage_code"] = "final"
    assert "<td>Финалист</td>" in render_kvn_team_seasons(dto, "Команда")
    dto["seasons"][0]["is_champion"] = True
    assert "<td>Чемпион</td>" in render_kvn_team_seasons(dto, "Команда")


@pytest.mark.parametrize("kind,title,visible", [
    ("text_block", " Список игр команды за 2022 год ", False),
    ("text_block", "СПИСОК ИГР КОМАНДЫ", False),
    ("text_block", "История: Список игр команды", True),
    ("table", "Список игр команды", True),
    ("text_block", "Обычная история", True),
])
def test_team_games_module_exclusion_matches_exact_react_predicate(monkeypatch, kind, title, visible):
    async def check():
        from types import SimpleNamespace
        from routes import competitions
        from services import public_html
        async def reader(id_or_slug, games=False): return {"seasons":[]}
        monkeypatch.setattr(competitions,"team_participations",reader)
        monkeypatch.setattr(public_html.LinkResolver,"resolve_document",AsyncMock(side_effect=lambda doc:doc))
        monkeypatch.setattr(public_html,"decorate_document",AsyncMock(side_effect=lambda doc:doc))
        document={"_id":"one","slug":"one","title":"Team","modules":[module(kind,title=title,content="GAMES_MODULE_MARKER",headers=["Header"],rows=[["GAMES_MODULE_MARKER"]])]}
        page=await public_html.load_html_page("teams","one",document=document,database=SimpleNamespace(),**OPTIONS)
        assert ("GAMES_MODULE_MARKER" in public_html.render_html_page(page)) is visible
        assert not any(block.anchor_id=="section-participations" for block in page.blocks)
    asyncio.run(check())
