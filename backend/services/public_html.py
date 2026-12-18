"""Read-only text projection shared by the isolated HTML pilots."""
from copy import deepcopy
from dataclasses import dataclass
from html import escape
import re
from urllib.parse import quote, urlsplit

from fastapi import HTTPException
from models.module_contract import MODULE_CONTRACT
from services.crud import get_by_id_or_slug
from services.foreign_agent_notices import decorate_document, NOTICE_TEXT
from services.html_text import parse_text, normalize_person_rich_text, safe_url
from services.link_resolver import LinkResolver
from services.page_metadata import PageMetadata, build_page_metadata
from services.html_projection import SafeHTML, TABLE_SCROLL_START, project_html
from services.kvn_stage_labels import kvn_stage_label
from services.kvn_team_layout import arrange_kvn_team_modules
from services.service_pages import is_support_article
from services.show_facts import public_show_facts
from services.news_display import news_display
from services.news_sources import public_news_sources, render_news_sources

_SIDEBAR = {m["type"] for m in MODULE_CONTRACT if m.get("rendering", {}).get("placement") == "sidebar"}
_TEXT_TYPES = {"text_block", "quote", "timeline"}
_HAS_HTML = re.compile(r"<\s*/?\s*[a-zA-Z][^>]*>")
_TAG_PATH_SAFE = "~!*'()-._"

@dataclass(frozen=True)
class TextBlock:
    heading: str
    body_text: str
    anchor_id: str | None = None
    table: tuple[tuple[str, ...], ...] = ()
    body_html: SafeHTML | None = None
    tags: tuple[str, ...] = ()

@dataclass(frozen=True)
class HtmlPage:
    metadata: PageMetadata
    heading: str
    blocks: tuple[TextBlock, ...]
    links: tuple[tuple[str, str], ...]
    notices: tuple[str, ...]
    canonical_path: str
    unsupported_types: tuple[str, ...]
    requested_path: str | None = None
    important_news: bool = False
    home_data: dict | None = None
    news_sources: tuple[tuple[str, str], ...] = ()
    article_tables: bool = False
    outcome: dict | None = None

def _text(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def _tag_values(values):
    return tuple(value for value in values if isinstance(value, str) and value) if isinstance(values, (list, tuple)) else ()


def _render_tags(tags):
    # Для тегов 4–7 на каждой ширине доступна только одна копия ссылки.
    # Скрытая часть внутри details сохраняет нативное управление с клавиатуры.
    links = [f'<a href="/tags/{escape(quote(tag, safe=_TAG_PATH_SAFE), quote=True)}">{escape(tag)}</a>' for tag in tags]
    prefix = "".join(links[:3])
    if len(tags) > 3:
        prefix += '<span class="hp-native-tags-desktop">' + "".join(links[3:7]) + '</span>'
    html = '<div class="hp-native-tags" role="group" aria-label="Теги"><div class="hp-native-tags-prefix">' + prefix + '</div>'
    if len(tags) > 3:
        mobile_only = " hp-native-tags-more--mobile" if len(tags) <= 7 else ""
        html += f'<details class="hp-native-tags-more{mobile_only}"><summary>'
        html += '<span class="hp-native-tags-collapsed">Все теги</span><span class="hp-native-tags-expanded">Свернуть теги</span>'
        html += '<span class="hp-native-tags-arrow" aria-hidden="true">▾</span></summary><div class="hp-native-tags-overflow">'
        html += '<span class="hp-native-tags-mobile">' + "".join(links[3:7]) + '</span>' + "".join(links[7:])
        html += '</div></details>'
    return html + '</div>'


def _clean_game_team_name(value):
    """Match utils/team.js cleanTeamName only for GameTable labels."""
    if not value:
        return ""
    cleaned = re.sub(r"<[^>]*>", "", str(value)).strip()
    suffix = re.search(r"\s+\(([^)]*)\)\s*$", cleaned)
    if suffix and not any(mark in suffix.group(1) for mark in ("«", "»", '"', "'")):
        cleaned = cleaned[:suffix.start()].strip()
    return cleaned


async def load_html_page(kind, slug, *, site_origin, indexing_enabled, default_image_url, document=None, database=None):
    document = deepcopy(document if document is not None else await get_by_id_or_slug(kind, slug, "Page not found", increment_views=False, editor=False))
    if document.get("status") not in {None, "", "published", "draft"}:
        raise HTTPException(status_code=404, detail="Page not found")
    canonical_season = kind == "kvn" and document.get("page_format") != "modules" and isinstance(document.get("season_data"), dict)
    if canonical_season:
        # React SeasonDetailPage owns this public view. Generic modules remain
        # stored as an editor archive and must not affect links, notices or OG.
        document["modules"] = []
    if kind == "teams":
        document["modules"] = [module for module in (document.get("modules") or []) if not (
            module.get("type") == "text_block" and
            ((module.get("data") or {}).get("title") or "").strip().lower().startswith("список игр команды"))]
    if kind == "kvn":
        from services.kvn_page_format import validate_modules_page
        if document.get("page_format") == "modules":
            if database is None:
                from utils.database import get_db
                database = await get_db()
            await validate_modules_page(database, document)
        document.pop("_season_write_claim", None)
    if canonical_season and database is not None:
        from services.competitions import load_public_protocol_ids
        from services.kvn_team_data import load_season_team_data
        document["protocol_game_ids"] = await load_public_protocol_ids(database, document)
        document["team_data"] = await load_season_team_data(database, document["season_data"])
    await LinkResolver.resolve_document(document)
    await decorate_document(document)
    metadata = build_page_metadata(kind, document, site_origin=site_origin, indexing_enabled=indexing_enabled, default_image_url=default_image_url)
    raw = document.get("modules") or []
    visible = sorted((m for m in raw if m.get("visible") is not False), key=lambda m: m.get("order") or 0)
    header_image = kind == "articles" and not is_support_article(document) and visible and visible[0].get("type") == "image"
    basis = [module for module in raw if module is not visible[0]] if header_image else raw
    selected = visible[1:] if header_image else visible
    selected = [m for m in selected if m.get("type") not in _SIDEBAR]
    kvn_team = kind == "teams" and not document.get("show_id")
    if kvn_team:
        fallback_intro = "" if _text(document.get("excerpt")) else _text(
            document.get("description") or (document.get("seo") or {}).get("meta_description"),
        )
        selected = arrange_kvn_team_modules(selected, document.get("history"), fallback_intro)
    kvn_has_history = kvn_team and any((module.get("data") or {}).get("anchor_id") == "history" for module in selected)
    if database is None and any(module.get("type") in {"poll", "episode_archive"} for module in selected):
        from utils.database import get_db
        database = await get_db()
    blocks, links = [], []
    person = kind == "people"
    kvn_timeline_seen = False
    kvn_timeline_years = {}

    def rich(heading, content, anchor=None, as_html=True, *, allow_disclosure=False):
        if as_html:
            text, found = parse_text(content)
            links.extend(found)
        else:
            text = _text(content)
        projected = project_html(content, allow_disclosure=allow_disclosure) if as_html else None
        if heading or text or anchor or projected:
            blocks.append(TextBlock(_text(heading), text, anchor, body_html=projected))

    def normalize(value):
        return normalize_person_rich_text(value) if person else value

    def table(heading, headers, rows):
        cells = []
        for row in [headers, *rows]:
            if not isinstance(row, (list, tuple)):
                continue
            clean = []
            for value in row:
                if isinstance(value, dict):
                    value = value.get("content") or value.get("text") or value.get("value") or ""
                source = str(value) if isinstance(value, (str, int, float)) else ""
                _, found = parse_text(source)
                links.extend(found)
                clean.append(project_html(source))
            if clean:
                cells.append(tuple(clean))
        if cells:
            blocks.append(TextBlock(_text(heading), "", table=tuple(cells)))

    if kind == "quizzes":
        rich("", document.get("description") or document.get("intro_text") or "")
        questions = document.get("questions") or []
        for module in selected:
            if module.get("type") == "quiz_questions":
                questions = (module.get("data") or {}).get("questions") or questions
        blocks.append(TextBlock("", f"Количество вопросов: {len(questions) if isinstance(questions, list) else 0}"))
        selected = [m for m in selected if m.get("type") in {"text_block", "image", "quote", "tags"}]

    for index, module in enumerate(selected):
        data = module.get("data") or {}
        kind_name = module.get("type")
        if kind_name == "tags":
            if tags := _tag_values(data.get("tags")):
                blocks.append(TextBlock(_text(data.get("title") or module.get("title")), "", tags=tags))
        elif kind_name == "text_block":
            title = data.get("title") or ("Подробнее" if not person and data.get("collapsed") else "")
            anchor = f"section-{index}" if person else (data.get("anchor_id") or re.sub(r"\s+", "-", _text(data.get("title")).lower()) or None)
            rich(title, normalize(data.get("content")), anchor)
        elif kind_name == "quote":
            text = _text(data.get("text"))
            author = _text(data.get("author"))
            blocks.append(TextBlock("", text + (" — " + author if author else "")))
        elif kind_name == "video":
            url = safe_url(data.get("url"), fragment=False)
            if url:
                links.append((_text(data.get("title")) or "Смотреть видео", url))
            if data.get("caption"):
                rich("", data["caption"], as_html=False)
        elif kind_name == "timeline":
            title = data.get("title") or ("Хронология" if person or kvn_team else "")
            period = _text(data.get("period")) if person else ""
            timeline_anchor = f"timeline-{index}" if person else None
            alias = ""
            if kvn_team:
                module_id = module.get("id")
                if module_id:
                    alias = f'<span id="p4-team-timeline-{escape(str(module_id), quote=True)}"></span>'
                timeline_anchor = None if kvn_timeline_seen else "timeline"
                if timeline_anchor and not kvn_has_history:
                    alias += '<span id="history"></span><span id="p4-team-history"></span>'
                kvn_timeline_seen = True
            rich(" ".join(filter(None, [period, _text(title)])), alias, timeline_anchor)
            events = data.get("events") or (data.get("items") if kvn_team else None) or []
            for number, event in enumerate(events):
                date = event.get("date") or event.get("year")
                heading = " ".join(filter(None, [_text(str(date) if kvn_team and date else date), _text(event.get("title"))]))
                description = normalize(event.get("description") or "")
                event_anchor = f"timeline-{index}-event-{number}" if person else None
                if kvn_team and (year := event.get("year")):
                    event_anchor = f"timeline-{year}"
                    count = kvn_timeline_years[event_anchor] = kvn_timeline_years.get(event_anchor, 0) + 1
                    if count > 1:
                        event_anchor += f"-event-{count}"
                rich(heading, description, event_anchor, bool(_HAS_HTML.search(description)))
            if person and not events:
                content = data.get("content_html") or normalize(data.get("content") or "")
                rich("", content, as_html=bool(data.get("content_html") or _HAS_HTML.search(content)))
        elif kind_name == "table":
            if data.get("rows"):
                table(data.get("title") or module.get("title"), data.get("headers") or [], data["rows"])
            elif data.get("content"):
                from services.modx_content import table_rows
                headers, rows = table_rows(data["content"])
                table(data.get("title") or module.get("title"), headers, rows)
        elif kind_name == "card_collection":
            for tab in data.get("tabs") or []:
                rich(tab.get("title"), "")
                for group in tab.get("groups") or []:
                    rich(group.get("title"), "")
                    for card in group.get("cards") or []:
                        label = _text(card.get("name") or card.get("title"))
                        rich("", label, as_html=False)
                        target = safe_url(card.get("url"))
                        if target and label:
                            links.append((label, target))
        elif kind_name == "poll" and database is not None:
            from services.polls import poll_for_public
            poll_id = data.get("poll_id") or data.get("id")
            if poll_id:
                try:
                    poll = await poll_for_public(database, str(poll_id), None)
                except HTTPException as exc:
                    if exc.status_code == 404: continue
                    raise
                rich(poll.get("question"), "")
                if poll.get("archive_mode"):
                    rich("", "Опрос находится в архиве. Голосование завершено.", as_html=False)
                elif poll.get("voting_closed"):
                    rich("", "Голосование завершено.", as_html=False)
                if poll.get("results_visible"):
                    rows = [[option.get("text") or "", option.get("votes", 0), str(option.get("percent", 0)) + "%"] for option in poll.get("options") or []]
                    table("Исторические результаты" if poll.get("archive_mode") else "Результаты", ["Вариант", "Голоса", "Процент"], rows)
                    rich("", "Всего голосов: " + str(poll.get("total_votes") or 0), as_html=False)
                else:
                    for option in poll.get("options") or []: rich("", option.get("text"), as_html=False)
        elif kind_name == "episode_archive" and database is not None:
            from services.show_episodes import public_questions
            archive_key = data.get("archive_key")
            if archive_key in {"kontakty", "gromkiy-vopros"}:
                cursor = database.show_episodes.find({"archive_key": archive_key, "status": "published"}).sort("episode_number", 1).limit(1000)
                async for episode in cursor:
                    rich(episode.get("guest"), "")
                    for question in public_questions(episode):
                        rich("", question.get("text"), as_html=False)
                        rich("", question.get("answer"), as_html=False)
        elif kind_name == "text" and person:
            content = data.get("content_html") or normalize(data.get("content") or "")
            rich("", content, f"text-{index}", bool(data.get("content_html") or _HAS_HTML.search(content)))
    if kind in {"articles", "news"} and not basis and document.get("content"):
        rich("", document["content"])
    if kind not in {"people", "articles", "quizzes"} and not canonical_season:
        rich("", document.get("description") or document.get("intro_text") or "")
        facts = public_show_facts(document) if kind == "shows" else document.get("facts") or {}
        if isinstance(facts, dict):
            table("Факты", ["Поле", "Значение"], list(facts.items()))
    if canonical_season:
        from urllib.parse import quote
        season = document.get("season_data") or {}

        def notes(heading, value):
            if isinstance(value, list):
                for note in value:
                    notes(heading, note)
            elif isinstance(value, dict):
                rich(value.get("title") or heading, value.get("content") or value.get("text") or value.get("description") or value.get("html") or "")
            elif isinstance(value, str):
                rich(heading, value)

        team_data = document.get("team_data") or {}

        def team_link(name, slug):
            # Сохранённый slug может пережить карточку. Доступные команды уже
            # загружены; непривязанные исторические названия остаются текстом.
            if isinstance(slug, str) and slug and (database is None or slug in team_data):
                return '<a href="/kvn/teams/' + quote(slug, safe="") + '">' + escape(name) + '</a>'
            return escape(name)

        def team_slug(team):
            return team if isinstance(team, str) else team.get("team_slug") or team.get("slug")

        def team_city(team):
            if isinstance(team, dict) and "city" in team:
                return team.get("city") or ""
            return (team_data.get(team_slug(team)) or {}).get("city") or ""

        def team_label(team):
            slug = team_slug(team)
            current = team_data.get(slug) or {}
            if isinstance(team, str):
                name = current.get("name") or team
            else:
                name = _text(team.get("team_name") or team.get("name") or team.get("title") or current.get("name") or slug)
            return team_link(name, slug)

        def game_team_label(team):
            name = _clean_game_team_name(team.get("team_name"))
            slug = team.get("team_slug")
            if slug:
                name = name or _clean_game_team_name((team_data.get(slug) or {}).get("name")) or str(slug)
            return team_link(name, slug)

        teams = season.get("all_teams") or []
        stages = season.get("stages") or []
        hosts = season.get("hosts") or ([season["host"]] if season.get("host") else [])
        editors = season.get("editors") or []
        year = season.get("year")
        if year: rich("Год", str(year), as_html=False)
        facts = document.get("facts") or {}
        if facts:
            # The editor's infobox takes priority even if all its rows are empty.
            summary = [[escape(key), value.strip()] for key, value in facts.items() if key and value.strip()]
        else:
            summary = []
            if (season.get("season_number") or 0) > 0: summary.append(["Сезон", season["season_number"]])
            if teams: summary.append(["Количество команд", len(teams)])
            if stages: summary.append(["Количество игр", sum(len(stage.get("games") or []) for stage in stages)])
            if hosts: summary.append(["Ведущий", ", ".join(str(host) for host in hosts)])
            if editors: summary.append(["Редактор", ", ".join(str(editor) for editor in editors)])
            winners = season.get("winners") or []
            if winners: summary.append(["Чемпионы", ", ".join(team_label(winner) for winner in winners)])
        if summary: table("Сводка сезона", ["Поле", "Значение"], summary)
        if season.get("intro_html"): rich("О сезоне", season["intro_html"])
        notes("Примечания к сезону", season.get("additional_notes"))
        for winner in season.get("winners") or []:
            if isinstance(winner, (str, dict)):
                city = team_city(winner)
                rich("Победители", team_label(winner) + (" — " + escape(_text(city)) if city else ""))
        if teams:
            table("Команды-участники", ["Команда", "Город"], [[team_label(team), team_city(team)] for team in teams])
        matrix = document.get("protocol_game_ids") or []
        for stage_index, stage in enumerate(stages):
            protocol_ids = matrix[stage_index] if stage_index < len(matrix) else []
            rich(kvn_stage_label(stage.get("name") or stage.get("title")), "")
            stage_notes = stage.get("notes")
            if isinstance(stage_notes, str):
                if stage_notes: rich("Примечания к этапу", stage_notes, as_html="<" in stage_notes)
            else:
                notes("Примечания к этапу", stage_notes)
            comment = stage.get("comment")
            if isinstance(comment, str) and comment.strip():
                rich("Комментарий к этапу", comment, as_html=False)
            additional_teams = stage.get("additional_teams") or []
            for team in additional_teams:
                if isinstance(team, dict): rich("Добор", team_label(team))
                elif isinstance(team, str): rich("Добор", team, as_html=False)
            if additional_teams and stage.get("additional_notes"):
                rich("Дополнительно", stage["additional_notes"], as_html=False)
            for game_index, game in enumerate(stage.get("games") or []):
                game_id = protocol_ids[game_index] if game_index < len(protocol_ids) else None
                rich(kvn_stage_label(game.get("name") or game.get("title") or "Игра", numbered=True), "", f"game-{game_id}" if game_id else None)
                rich("Дата", game.get("date"), as_html=False)
                rich("Ведущий", game.get("host"), as_html=False)
                jury = game.get("jury") or []
                rich("Жюри", ", ".join(member if isinstance(member, str) else _text(member.get("name")) for member in jury if isinstance(member, (str, dict))), as_html=False)
                notes("Примечания к игре", game.get("notes"))
                contests = [item if isinstance(item, str) else item.get("name") or item.get("title") for item in game.get("contests") or [] if isinstance(item, (str, dict))]
                teams = [team for team in game.get("teams") or [] if isinstance(team, dict)]
                for team in teams:
                    for contest in (team.get("scores") or {}):
                        if contest not in contests: contests.append(contest)
                contests = [contest for contest in contests if isinstance(contest, str)]
                rows = []
                for team in teams:
                    scores = team.get("scores") or {}
                    total = team.get("total") if team.get("total") is not None else team.get("score", "")
                    status = ", ".join(label for field, label in [("is_winner", "Победитель"), ("passed", "Проходит дальше"), ("is_additional", "Добор")] if team.get(field))
                    rows.append([team.get("place", ""), game_team_label(team), team.get("city", ""), *[scores.get(contest, "") for contest in contests], total, status])
                    notes("Примечание команды", team.get("notes"))
                table("Результаты", ["Место", "Команда", "Город", *contests, "Итог", "Результат"], rows)
        for section in season.get("extra_sections") or []:
            notes("Дополнительные материалы", section)
    if kind == "teams" and database is not None and document.get("_id"):
        from services.public_reads import invoke_public_read
        from services.public_html_participations import render_kvn_team_seasons, render_team_participations
        participations = await invoke_public_read(database, "team_participations", id_or_slug=str(document["_id"]), games=True)
        team_name = document.get("name") or document.get("title")
        if document.get("show_id"):
            fragment = render_team_participations(participations, team_name)
            if fragment:
                rich("Телевизионные лиги КВН", fragment, "section-participations")
        else:
            fragment = render_kvn_team_seasons(participations, team_name)
            if fragment:
                rich("Игры и сезоны", fragment, "section-participations", allow_disclosure=True)
    excerpt = _text(document.get("excerpt"))
    display = news_display(document) if kind == "news" else {}
    if excerpt and not canonical_season and not display.get("hide_duplicate_excerpt"):
        blocks.insert(0, TextBlock("", excerpt))
    show_tags = kind not in {"people", "teams", "shows"} or any(m.get("type") == "tags_cloud" for m in visible)
    if show_tags and (tags := _tag_values(document.get("tags"))):
        blocks.insert(0, TextBlock("", "", tags=tags))
    notices = (NOTICE_TEXT,) if document.get("foreign_agent_notice") else ()
    heading = _text(document.get("title")) or _text(document.get("name")) or "Humorpedia"
    if person and document.get("foreign_agent"):
        heading += "*"
    supported = _TEXT_TYPES | {"table", "card_collection", "episode_archive", "poll", "video", "tags"} | ({"text"} if person else set())
    return HtmlPage(metadata, heading, tuple(blocks), tuple(dict.fromkeys(links)), notices,
                    urlsplit(metadata.canonical_url).path,
                    tuple(dict.fromkeys(m.get("type", "unknown") for m in selected if m.get("type") not in supported)),
                    article_tables=kind == "articles" and document.get("status") == "published" and not is_support_article(document),
                    important_news=kind == "news" and document.get("important") is True,
                    outcome=display.get("result_link"),
                    news_sources=tuple((item["title"], item["url"]) for item in public_news_sources(document.get("sources"))) if kind == "news" else ())

def render_html_page(page):
    meta = page.metadata
    news_mark = '<span role="img" aria-label="Важная новость" title="Важная новость">🔥</span>&nbsp;' if page.important_news else ''
    def tag(key, value, attribute="property"):
        return f'<meta {attribute}="{key}" content="{escape(value, quote=True)}">'
    head = [
        '<!doctype html>', f'<html lang="{meta.lang}"><head><meta charset="utf-8">',
        f'<title>{escape(meta.title)}</title>',
        tag("description", meta.description, "name"), tag("robots", meta.robots, "name"),
        f'<link rel="canonical" href="{escape(meta.canonical_url, quote=True)}">',
        tag("og:title", meta.title), tag("og:description", meta.description),
        tag("og:url", meta.canonical_url), tag("og:type", meta.og_type),
        tag("og:image", meta.image_url), tag("og:image:alt", meta.image_alt),
        tag("og:locale", meta.locale), tag("og:site_name", "Humorpedia"),
        '</head><body><main><article>', f'<h1>{news_mark}{escape(page.heading, quote=True)}</h1>',
    ]
    for block in page.blocks:
        anchor = f' id="{escape(str(block.anchor_id), quote=True)}"' if block.anchor_id is not None else ""
        head.append(f"<section{anchor}>")
        if block.heading:
            head.append(f'<h2>{escape(block.heading)}</h2>')
        if block.tags:
            head.append(_render_tags(block.tags))
        if block.body_html:
            content = str(block.body_html)
            head.append('<div class="hp-article-tables">' + content + "</div>"
                        if getattr(page, "article_tables", False) and "<table" in content else content)
        elif block.body_text:
            head.append(f'<p>{escape(block.body_text)}</p>')
        if block.table:
            head.append(TABLE_SCROLL_START + "<table><thead><tr>" + "".join(f"<th>{cell if isinstance(cell, SafeHTML) else escape(cell)}</th>" for cell in block.table[0]) + "</tr></thead><tbody>")
            for row in block.table[1:]:
                head.append("<tr>" + "".join(f"<td>{cell if isinstance(cell, SafeHTML) else escape(cell)}</td>" for cell in row) + "</tr>")
            head.append("</tbody></table></div>")
        head.append("</section>")
    if page.outcome:
        href = escape(page.outcome["href"], quote=True)
        head.append(f'<p><a class="hp-news-outcome" href="{href}">{escape(page.outcome["title"])}</a></p>')
    head.append(render_news_sources(page.news_sources))
    head.extend(f'<p role="note">{escape(note)}</p>' for note in page.notices)
    head.append('</article>')
    if page.links:
        head.append('<nav aria-label="Ссылки в тексте"><ul>')
        head.extend(f'<li><a href="{escape(url, quote=True)}">{escape(label)}</a></li>' for label, url in page.links)
        head.append('</ul></nav>')
    head.append('</main></body></html>')
    return "".join(head)
