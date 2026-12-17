"""Anonymous public route resolution for HTML and React metadata. No writers."""
from dataclasses import replace
from html import escape
import re
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

from fastapi import HTTPException
from services.html_text import plain_text
from services.link_resolver import OLD_URL_COLLECTIONS, URL_BUILDERS, direct_query
from services.page_metadata import build_page_metadata, validate_origin
from services.public_html import HtmlPage, TextBlock, load_html_page
from services.show_teams import KVN_ONLY
from services.html_projection import project_html
from services.homepage import public_homepage
from services.public_home import load_home_data
from services.polls import home_poll
from services.public_reads import read_directory, invoke_public_read
from services.public_static_pages import STATIC_CONTENT_PATHS, read_static_pages
from services.service_pages import SUPPORT_PATH, SUPPORT_SLUG, SUPPORT_ALIASES, is_removed_path

PUBLIC_STATUSES = {None, "", "published", "draft"}
DIRECTORIES = {
    "/people": ("people", "Люди"), "/articles": ("articles", "Статьи"),
    "/news": ("news", "Новости"), "/shows": ("shows", "Шоу"),
    "/quizzes": ("quizzes", "Квизы"), "/city": ("cities", "География"),
    "/teams": ("teams", "Команды КВН"), "/kvn/teams": ("teams", "Команды КВН"),
}
TEAM_CATEGORIES = {"kvn", "zvezdy-ntv", "igra", "liga-gorodov", "improv-teams"}
STATIC_PAGES = {
    "/": ("Humorpedia — энциклопедия юмора и КВН", "Люди, команды КВН, шоу, новости, статьи и квизы."),
    "/kvn/vl-kvn/vl-jury": ("Статистика жюри Высшей лиги КВН", "Составы жюри и результаты игр Высшей лиги КВН."),
}


def require_public(document):
    if not document or document.get("status") not in PUBLIC_STATUSES:
        raise HTTPException(404, "Page not found")
    return document


def normalized_query(query):
    try:
        pairs = parse_qsl(query, keep_blank_values=True, max_num_fields=50)
    except ValueError as exc:
        raise HTTPException(404, "Invalid public query") from exc
    pairs = [(k, v) for k, v in pairs if not k.lower().startswith("utm_") and k.lower() not in {"gclid", "fbclid", "yclid"}]
    return urlencode(sorted(pairs)), dict(pairs)


def collection_metadata(path, heading, description, query, *, options, noindex=False):
    metadata = build_page_metadata("articles", {"slug": "public-page", "title": heading, "excerpt": description, "status": "published"}, **options)
    canonical_query, parameters = normalized_query(query)
    canonical = validate_origin(options["site_origin"]) + directory_path(path)
    if canonical_query:
        canonical += "?" + canonical_query
    filtered = any(key != "page" for key in parameters)
    return replace(metadata, canonical_url=canonical, og_type="website", robots="noindex,follow" if noindex or filtered else metadata.robots)


def public_link(kind, document):
    if kind == "page" and document.get("path") == SUPPORT_PATH:
        return (plain_text(document.get("title") or "Поддержать проект"), SUPPORT_PATH)
    if document.get("status") not in PUBLIC_STATUSES:
        return None
    if kind in URL_BUILDERS:
        from services.page_metadata import canonical_document_url
        target = urlsplit(canonical_document_url(kind, document, site_origin="https://humorpedia.ru")).path
    elif kind in {"sections", "wiki"} and document.get("full_path"):
        target = "/" + str(document["full_path"]).strip("/")
    else:
        return None
    if is_removed_path(target):
        return None
    label = plain_text(document.get("title") or document.get("name") or document.get("full_name") or "Материал")
    if kind == "news" and document.get("important") is True:
        label = "🔥\u00a0" + label
    return (label, target)


def directory_path(path):
    # A tag is one opaque value even when it contains a slash.
    return '/tags/' + quote(path[6:], safe='') if path.startswith('/tags/') else quote(path, safe='/')


def page_url(path, parameters, number):
    parameters = dict(parameters)
    if number == 1: parameters.pop("page", None)
    else: parameters["page"] = str(number)
    query = urlencode(sorted(parameters.items()))
    return directory_path(path) + ("?" + query if query else "")


async def directory_page(db, path, query, *, options):
    canonical_query, parameters = normalized_query(query)
    search = parameters.get("q", "").strip()
    tag = path.removeprefix("/tags/") if path.startswith("/tags/") else None
    searching = path == "/search" or tag is not None
    category = path.removeprefix("/teams/") if path.startswith("/teams/") else "kvn"
    if path.startswith("/teams/"):
        if category not in TEAM_CATEGORIES: raise HTTPException(404, "Unknown team category")
        kind, heading = "teams", "Команды: " + category
    elif searching:
        kind, heading = None, "Тег: " + tag if tag is not None else "Поиск" + (": " + search if search else "")
    else:
        kind, heading = DIRECTORIES[path]
    try: page_number = max(1, int(parameters.get("page") or "1"))
    except (TypeError, ValueError): page_number = 1
    if page_number > 10000: raise HTTPException(404, "Page outside catalog")
    links, blocks = [], []
    if searching:
        if tag is not None:
            data = await invoke_public_read(db, "tags", tag=tag, skip=(page_number - 1) * 20, limit=20)
        elif len(search) >= 2:
            search_type = parameters.get("type")
            if search_type not in {"person", "team", "show", "article", "news", "kvn", "content"}:
                search_type = None
            data = await invoke_public_read(db, "search", q=search[:200], types=search_type, limit=100,
                                            content_offset=(page_number - 1) * 100 if search_type == 'content' else 0,
                                            include_content_total=True)
        else:
            data = {"total": 0, "results": {}}
        groups = (data.get("results") or {}) if tag is not None else data
        aliases = {"person":"people", "team":"teams", "show":"shows", "article":"articles", "quiz":"quizzes", "city":"cities", "section":"sections"}
        ranked_links = []
        if isinstance(groups, dict):
            for group, result in groups.items():
                items = result.get("items", []) if isinstance(result, dict) else result if isinstance(result, list) else []
                for document in items:
                    source = document.get("source_type") if group == "content" else group
                    collection = aliases.get(source, source)
                    try: link = public_link(collection, document)
                    except (ValueError, TypeError, KeyError): continue
                    if link:
                        if collection == "teams":
                            show = document.get("show")
                            facts = document.get("facts")
                            city = plain_text(facts.get("Город")) if isinstance(facts, dict) else ""
                            project = show.get("title") if isinstance(show, dict) else None
                            context = project or ("КВН · " + city if city else "КВН")
                            link = (link[0] + " · " + plain_text(context), link[1])
                        if group == "content" and document.get("search_excerpt"):
                            link = (link[0] + " · " + plain_text(document["search_excerpt"]), link[1])
                        ranked_links.append((document.get('search_rank', 10**9), link))
        links.extend(link for _, link in sorted(ranked_links, key=lambda item: item[0]))
        total = int(data.get("total") or data.get("total_count") or len(links))
        if tag is None and 'content_total' in data:
            total = int(data['content_total']) + sum(len(items) for group, items in groups.items()
                                                    if group != 'content' and isinstance(items, list))
        blocks.append(TextBlock("", f"Найдено материалов: {total}"))
        if tag is None and len(search) >= 2:
            links.extend((label, '/search?' + urlencode({'q': search, **({'type': value} if value else {})}))
                         for value, label in ((None, 'Все'), ('content', 'Содержимое')))
            if parameters.get('type') == 'content':
                pages = max(1, (int(data.get('content_total') or 0) + 99) // 100)
                if page_number > pages: raise HTTPException(404, 'Page outside content results')
                if page_number > 1: links.append(('Предыдущая страница', page_url(path, parameters, page_number - 1)))
                if page_number < pages: links.append(('Следующая страница', page_url(path, parameters, page_number + 1)))
        if tag is not None:
            pages = max([1, *((int(group.get('count') or 0) + 19) // 20
                             for group in groups.values() if isinstance(group, dict))])
            if page_number > pages: raise HTTPException(404, "Page outside tag results")
            if page_number > 1: links.append(("Предыдущая страница", page_url(path, parameters, page_number - 1)))
            if page_number < pages: links.append(("Следующая страница", page_url(path, parameters, page_number + 1)))
    else:
        data = await read_directory(db, kind, page=page_number, category=category, parameters=parameters)
        for document in data.get("items") or []:
            try: link = public_link(kind, document)
            except (ValueError, TypeError, KeyError): continue
            if link: links.append(link)
        total = int(data.get("total") or 0)
        size = int(data.get("limit") or (12 if kind in {"articles", "news", "shows", "quizzes"} else 24))
        pages = max(1, (total + size - 1) // size)
        if page_number > pages: raise HTTPException(404, "Page outside catalog")
        blocks.append(TextBlock("", f"Всего материалов: {total}. Страница {page_number} из {pages}."))
        if page_number > 1: links.append(("Предыдущая страница", page_url(path, parameters, page_number - 1)))
        if page_number < pages: links.append(("Следующая страница", page_url(path, parameters, page_number + 1)))
    metadata = collection_metadata(path, heading, "Материалы Humorpedia: " + heading, query, options=options, noindex=searching)
    canonical_path = urlsplit(metadata.canonical_url).path + ("?" + canonical_query if canonical_query else "")
    return HtmlPage(metadata, heading, tuple(blocks), tuple(links), (), canonical_path, ())


async def static_page(db, path, query, *, options):
    home_data = None
    if path in STATIC_CONTENT_PATHS:
        data = read_static_pages()[path]
        heading, description = data["title"], data["description"]
        blocks = [TextBlock("", plain_text(data["html"]), body_html=project_html(data["html"]))]
    else:
        heading, description = STATIC_PAGES[path]
        blocks = [TextBlock("", description)]
    links = []
    if path == "/":
        homepage = await public_homepage(db)
        home_data = await load_home_data(db, homepage, read_feed=invoke_public_read, read_poll=home_poll)
        heading = homepage["title"]
        quick_links = homepage["links"]
        if quick_links:
            markup = '<ul>' + ''.join(f'<li><a href="{escape(link["path"], quote=True)}">{escape(link["label"])}</a></li>' for link in quick_links) + '</ul>'
            blocks.append(TextBlock("", "", body_html=project_html(markup)))
        for kind in ("news", "articles"):
            feed = homepage[kind]
            if not feed["enabled"]:
                continue
            documents = home_data[kind]
            blocks.append(TextBlock(feed["title"], "", body_html=project_html(
                f'<p><a href="/{kind}">{escape(feed["more_label"])}</a></p>')))
            for document in documents:
                link = public_link(kind, document)
                if link: links.append(link)
                blocks.append(TextBlock(link[0] if link else plain_text(document.get("title")), plain_text(document.get("excerpt") or "")))
        if homepage["random_enabled"]:
            cards = []
            kinds = {"team": "teams", "person": "people", "show": "shows", "quiz": "quizzes"}
            for card in homepage["cards"]:
                if not card["enabled"]:
                    continue
                if card["kind"] == "poll":
                    poll = home_data["poll"]
                    if poll:
                        cards.append(TextBlock(card.get("label") or "Опрос", plain_text(poll["question"])))
                elif card.get("item") and (link := public_link(kinds[card["kind"]], card["item"])):
                    label, target = link
                    cards.append(TextBlock(card.get("label") or label, "", body_html=project_html(
                        f'<p><a href="{escape(target, quote=True)}">{escape(label)}</a></p>')))
            if cards:
                blocks.append(TextBlock(homepage["random_title"], ""))
                blocks.extend(cards)
    elif path == "/kvn/vl-kvn/vl-jury":
        data = await invoke_public_read(db, "jury", league_slug="vl-kvn", min_year=None, max_year=None)
        rows = []
        for member in data.get("jury_members") or []:
            rows.append("<tr><td>" + escape(str(member.get("name") or "")) + "</td><td>" + str(int(member.get("games_count") or 0)) + "</td><td>" + escape(", ".join(str(year) for year in member.get("years") or [])) + "</td></tr>")
            games = []
            for game in member.get("games") or []:
                team_labels = []
                for slug in game.get("teams") or []:
                    label = (data.get("team_names") or {}).get(slug, slug)
                    target = "/kvn/teams/" + quote(str(slug), safe="")
                    team_labels.append('<a href="' + target + '">' + escape(str(label)) + '</a>')
                games.append("<tr>" + "".join("<td>" + escape(str(game.get(key) or "")) + "</td>" for key in ["year", "season_name", "stage_name", "game_name", "game_date"]) + "<td>" + ", ".join(team_labels) + "</td></tr>")
            detail = "<table><thead><tr><th>Год</th><th>Сезон</th><th>Этап</th><th>Игра</th><th>Дата</th><th>Команды</th></tr></thead><tbody>" + "".join(games) + "</tbody></table>"
            blocks.append(TextBlock(plain_text(member.get("name")), "", body_html=project_html(detail)))
        summary = "<table><thead><tr><th>Участник жюри</th><th>Игр</th><th>Годы</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
        blocks.insert(0, TextBlock("Общая статистика", "", body_html=project_html(summary)))
    metadata = collection_metadata(path, heading, description, query, options=options)
    canonical_query, _ = normalized_query(query)
    return HtmlPage(metadata, heading, tuple(blocks), tuple(links), (), path + ("?" + canonical_query if canonical_query else ""), (), home_data=home_data)


async def load_public_path(db, path, query="", *, options, allow_legacy=True):
    """Resolve exactly one public route; unknown routes fail closed with 404."""
    if is_removed_path(path):
        raise HTTPException(404, "Page not found")
    if path == SUPPORT_PATH or path in SUPPORT_ALIASES:
        document = require_public(await db.articles.find_one({"slug": SUPPORT_SLUG}))
        return await load_html_page("articles", SUPPORT_SLUG, document=document, database=db, **options)
    aliases = {"/index.html":"/", "/policy.html":"/policy", "/contacts.html":"/contacts", "/novosti":"/news", "/quiz":"/quizzes", "/show":"/shows", "/kvn/team":"/teams", "/rezultaty-poiska.html":"/search", "/kvn/teams":"/teams", "/teams/kvn":"/teams"}
    if path in {"/sluzhebnye", "/error-403.html", "/error-404.html", "/error-503.html", "/user-data.html", "/all-users.html", "/all-users/profile-preview.html"}:
        raise HTTPException(404, "Technical or excluded legacy page")
    if path == "/stati-po-tegu.html":
        _, parameters = normalized_query(query)
        tag = parameters.pop("tag", "")
        return await load_public_path(db, "/tags/" + tag if tag else "/search", urlencode(parameters), options=options, allow_legacy=False)
    if path in aliases:
        target = aliases[path]
        _, parameters = normalized_query(query)
        if target == "/search" and "q" not in parameters:
            value = parameters.pop("search", None) or parameters.pop("query", None)
            if value: parameters["q"] = value
        return await load_public_path(db, target, urlencode(parameters), options=options, allow_legacy=False)
    if path in DIRECTORIES or path == "/search" or path.startswith(("/tags/", "/teams/")):
        if path.startswith("/tags/") and not path[6:]:
            raise HTTPException(404, "Unknown tag route")
        return await directory_page(db, path, query, options=options)
    if path in STATIC_PAGES or path in STATIC_CONTENT_PATHS:
        return await static_page(db, path, query, options=options)
    direct = direct_query(path.strip("/"))
    document = None
    kind = None
    if direct:
        kind, field, value = direct
        lookup = {field: value}
        if kind == "teams" and field == "slug":
            lookup.update(KVN_ONLY)
        document = await db[kind].find_one(lookup)
        if document:
            require_public(document)
    if document is None:
        section = await db.sections.find_one({"full_path": path})
        if section:
            require_public(section)
            metadata = collection_metadata(path, section.get("title") or section.get("name") or "Раздел", plain_text(section.get("description") or ""), query, options=options, noindex=section.get("status") != "published")
            proxy = {**section, "slug": "public-section", "title": section.get("title") or section.get("name") or "Раздел"}
            projected = await load_html_page("articles", "public-section", document=proxy, database=db, **options)
            return replace(projected, metadata=metadata, canonical_path=path)
    if document is None and allow_legacy:
        # Stored aliases have precedence over pattern recognition; every target is rechecked.
        for candidate_kind in (*OLD_URL_COLLECTIONS, "sections"):
            candidate = await db[candidate_kind].find_one({"old_urls": path})
            if candidate:
                require_public(candidate)
                if candidate_kind == "sections":
                    target = candidate.get("full_path")
                else:
                    target = URL_BUILDERS[candidate_kind](candidate)
                if not target or target.rstrip("/") == path.rstrip("/"):
                    raise HTTPException(404, "Invalid legacy target")
                return await load_public_path(db, target.rstrip("/") or "/", "", options=options, allow_legacy=False)
        from routes.redirects import _try_pattern_redirect
        target = _try_pattern_redirect(path)
        if target and target.rstrip("/") != path.rstrip("/"):
            return await load_public_path(db, target.rstrip("/"), "", options=options, allow_legacy=False)
    if document is None:
        raise HTTPException(404, "Page not found")
    return await load_html_page(kind, str(document["_id"]), document=document, database=db, **options)
