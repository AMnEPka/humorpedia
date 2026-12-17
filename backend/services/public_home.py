"""Опубликованные карточки и первый экран главной в общей геометрии P4."""
from datetime import datetime, timezone, timedelta
from html import escape
from urllib.parse import quote
import random
import re

from services.homepage import CARD_FIELDS, COLLECTIONS, available_home_item
from services.html_text import safe_url, plain_text, normalize_person_rich_text


_MEDIA = {"photo", "logo", "cover_image", "image", "poster"}
_FIELDS = set(CARD_FIELDS) - {"facts"}
_KINDS = {"team": "Команда КВН", "person": "Человек", "show": "Шоу", "quiz": "Квиз"}
_ARROW = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6"/></svg>'


def _media(value):
    if isinstance(value, dict):
        value = value.get("url") or value.get("thumbnail")
    if not isinstance(value, str) or not value.strip():
        return None
    value = re.sub(r"/pattern-(\d)\.(?:jpe?g|png)$", r"/pattern/\1.jpg", value, flags=re.I)
    return safe_url(value if value.startswith(("/", "http:", "https:")) else "/" + value, fragment=False)


def _question_count(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return 0
    if isinstance(value, str) and not re.fullmatch(r"[+-]?[0-9]+", value.strip()):
        return 0
    try:
        count = int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    return count if count >= 0 and (not isinstance(value, float) or value == count) else 0


def _card(document):
    # Снимок доступен публично: включаем только поля карточки, а не весь документ БД.
    if not document or document.get("status", "published") != "published" or not document.get("slug"):
        return None
    result = {}
    for key in _FIELDS:
        if key not in document:
            continue
        value = document[key]
        if key == "questions_count":
            result[key] = _question_count(value)
        elif key in _MEDIA:
            result[key] = _media(value)
        elif isinstance(value, (str, int, float, bool)) or value is None:
            result[key] = value
        elif key == "published_at" and isinstance(value, datetime):
            result[key] = value.isoformat()
    return result


def _placeholder(item):
    key = str(item.get("slug") or item.get("_id") or item.get("id") or item.get("title") or item.get("name") or "humorpedia")
    value = 0
    units = key.encode("utf-16-le")
    for offset in range(0, len(units), 2):
        value = (value * 31 + int.from_bytes(units[offset:offset + 2], "little")) & 0xffffffff
    return f"/media/imported/images/pattern/{value % 4 + 1}.jpg"


def _timestamp(value):
    try:
        date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return (date if date.tzinfo else date.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, TypeError, OverflowError, OSError):
        return 0


def cover(item, kind="article"):
    fields = {"team": ("logo", "poster", "photo", "image", "cover_image"),
              "person": ("photo", "cover_image", "image", "poster"),
              "show": ("poster", "cover_image", "image"),
              "quiz": ("cover_image", "poster", "image")}.get(kind, ("cover_image", "image", "poster"))
    return next((url for field in fields if (url := _media(item.get(field))) and not re.search(r"/images/pattern(?:-|/)", url, re.I)), _placeholder(item))


async def load_home_data(db, settings, *, read_feed, read_poll, exclude_random=None, prefer_random=None):
    result = {"settings": settings, "news": [], "articles": [], "random": [], "poll": None}
    for kind, limit in (("news", 3), ("articles", 6)):
        feed = settings[kind]
        if not feed["enabled"]:
            continue
        documents = feed.get("items", []) if feed["mode"] == "manual" else (
            await read_feed(db, kind, skip=0, limit=limit, status="published", sort="-published_at")
        ).get("items", [])
        items = [item for doc in documents if (item := _card(doc))]
        if feed["mode"] != "manual":
            if kind == "articles":
                items = sorted(items, key=lambda item: cover(item) == _placeholder(item))[:2]
            else:
                items = sorted(items, key=lambda item: _timestamp(item.get("published_at")), reverse=True)[:3]
        result[kind] = items
    if settings["random_enabled"]:
        for card in settings["cards"]:
            if not card["enabled"]:
                continue
            kind = card["kind"]
            if kind == "poll":
                result["poll"] = await read_poll(db, None)
                continue
            document = card.get("item")
            if card["mode"] != "manual":
                collection = db[COLLECTIONS[kind]]
                query = available_home_item(kind)
                if kind == "show":
                    roots = {**query, "$and": [{"full_path": {"$not": {"$regex": "/"}}}]}
                    if await collection.count_documents(roots):
                        query = roots
                excluded_slug = (exclude_random or {}).get(kind)
                alternative = {**query, "full_path" if kind == "show" and "/" in excluded_slug else "slug": {"$ne": excluded_slug}} if excluded_slug else query
                if excluded_slug and await collection.count_documents(alternative):
                    query = alternative
                preferred_slug = (prefer_random or {}).get(kind)
                preferred = {**query, "full_path" if kind == "show" and "/" in preferred_slug else "slug": preferred_slug} if preferred_slug else None
                if preferred and await collection.count_documents(preferred):
                    query = preferred
                count = await collection.count_documents(query)
                # Небольшая случайная выборка отдаёт приоритет настоящим обложкам без сканирования коллекции.
                offset = random.randrange(count) if count else 0
                documents = await collection.find(query, CARD_FIELDS).skip(offset).limit(8).to_list(8)
                if len(documents) < min(count, 8):
                    documents += await collection.find(query, CARD_FIELDS).limit(min(count, 8) - len(documents)).to_list(min(count, 8) - len(documents))
                document = next((item for item in documents if cover(item, kind) != _placeholder(item)), documents[0] if documents else None)
            if item := _card(document):
                result["random"].append([kind, item])
    result['seasons'] = await load_home_seasons(db)
    result['recent_updates'] = await load_recent_updates(db)
    # В настройках снимка нужны только параметры оформления: карточки уже отобраны отдельно.
    result["settings"] = {**settings,
        "news": {k: v for k, v in settings["news"].items() if k != "items"},
        "articles": {k: v for k, v in settings["articles"].items() if k != "items"},
        "cards": [{k: v for k, v in card.items() if k != "item"} for card in settings.get("cards", [])]}
    return result


def _heading(identity, title, path=None, label=None):
    link = f'<a href="{path}" class="hp-p4-editorial-link">{escape(label)} {_ARROW}</a>' if path else ""
    return f'<div class="hp-p4-home-section-heading"><h2 id="{identity}">{escape(title)}</h2>{link}</div>'


def _image(item, kind="article"):
    fit = "contain" if kind == "quiz" else "cover"
    return ('<div class="relative isolate overflow-hidden bg-slate-100 hp-p4-home-cover">'
            f'<img src="{escape(cover(item, kind), quote=True)}" alt="" loading="eager" '
            f'class="relative z-10 h-full w-full object-{fit}"></div>')


def _date(value):
    try:
        date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return date.astimezone(timezone(timedelta(hours=3))).strftime("%d.%m.%Y")
    except (ValueError, TypeError):
        return ""


def _render_feed(kind, feed, items):
    identity = "p4-home-" + kind
    html = [f'<section aria-labelledby="{identity}">' + _heading(identity, feed["title"], "/" + kind, feed["more_label"])]
    if kind == "news":
        html.append(f'<ul class="hp-p4-news-list" data-mode="{feed["mode"]}">')
        for item in items:
            mark = '<span role="img" aria-label="Важная новость" title="Важная новость" class="ms-1">🔥</span>' if item.get("important") is True else ""
            date = item.get("published_at") or ""
            html.append(f'<li><a href="/news/{escape(item["slug"], quote=True)}"><time datetime="{escape(str(date), quote=True)}">{_date(date)}</time><strong>{escape(item.get("title") or "")}{mark}</strong></a></li>')
        html.append('</ul>' if items else '</ul><p>Нет новостей</p>')
    else:
        html.append('<div class="hp-p4-article-links">')
        for item in items:
            date = item.get("published_at") or ""
            html.append(f'<a class="hp-p4-home-card" href="/articles/{escape(item["slug"], quote=True)}">{_image(item)}<div><h3>{escape(item.get("title") or "")}</h3><time datetime="{escape(str(date), quote=True)}">{_date(date)}</time></div></a>')
        html.append('</div>' if items else '</div><p>Нет статей</p>')
    return ''.join(html) + '</section>'


def _render_random(data):
    settings = data["settings"]
    if not settings["random_enabled"] or not (data["random"] or data["poll"]):
        return ""
    heading = _heading("p4-home-random", settings["random_title"])
    if any(card["enabled"] and card.get("mode") != "manual" and card["kind"] != "poll" for card in settings["cards"]):
        heading = heading[:-6] + '<button type="button" class="hp-p4-editorial-link hp-home-shuffle" disabled><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m18 14 4 4-4 4m-8-8L2 22M2 2l20 20M18 2l4 4-4 4m-8 4L22 2"/></svg>Ещё наугад</button></div>'
    html = ['<section class="hp-p4-home-section hp-p4-home-discovery" aria-labelledby="p4-home-random">', heading, '<div class="hp-p4-home-random">']
    for card in settings["cards"]:
        kind = card["kind"]
        if not card["enabled"]:
            continue
        if kind == "poll":
            if poll := data["poll"]:
                html.append('<article class="hp-p4-home-card hp-home-poll"><div><div class="hp-home-poll-heading">'
                            f'<small>{escape(card.get("label") or "Опрос")}</small><h3>{escape(poll["question"])}</h3></div>'
                            '<ul class="hp-home-poll-options" aria-label="Варианты ответа">')
                for option in poll["options"]:
                    label = escape(option["text"])
                    html.append(f'<li class="hp-home-poll-row"><span class="hp-home-poll-size" aria-hidden="true">{label}</span><span class="hp-home-poll-choice"><span class="hp-home-poll-circle" aria-hidden="true"></span><span>{label}</span></span></li>')
                html.append('</ul><p class="hp-home-poll-feedback">Голосование после загрузки страницы.</p></div></article>')
            continue
        item = next((item for item_kind, item in data["random"] if kind == item_kind), None)
        if not item:
            continue
        prefix = {"team": "/kvn/teams/", "person": "/people/", "show": "/shows/", "quiz": "/quizzes/"}[kind]
        target = prefix + str(item.get("full_path") or item["slug"] if kind == "show" else item["slug"])
        label = card.get("label") or _KINDS[kind]
        if kind == "quiz" and not card.get("label") and (count := item.get("questions_count", 0)) > 0:
            label += " · " + _plural(count, "вопрос", "вопроса", "вопросов")
        html.append(f'<a class="hp-p4-home-card hp-p4-home-card--{kind}" href="{escape(target, quote=True)}">{_image(item, kind)}<div><small>{escape(label)}</small><h3>{escape(item.get("title") or item.get("name") or "")}</h3></div></a>')
    return ''.join(html) + '</div></section>'


def render_home(data):
    settings = data["settings"]
    html = ['<div class="hp-p4-home">', f'<h1 class="sr-only">{escape(settings["title"])}</h1>']
    if settings["links"]:
        html.append('<nav class="hp-p4-home-quick-links" aria-label="Каталоги">' + ''.join(
            f'<a href="{escape(link["path"], quote=True)}">{escape(link["label"])}</a>' for link in settings["links"]) + '</nav>')
    html.append(_render_seasons(data.get("seasons", [])))
    html.append(_render_random(data))
    if settings["news"]["enabled"] or settings["articles"]["enabled"] or data.get("recent_updates"):
        single = " hp-p4-home-grid--single" if not (settings["news"]["enabled"] and settings["articles"]["enabled"]) else ""
        html.append(f'<div class="hp-p4-home-grid{single}">')
        for kind in ("news", "articles"):
            if settings[kind]["enabled"]:
                html.append(_render_feed(kind, settings[kind], data[kind]))
        html.append(_render_recent_updates(data.get("recent_updates", [])))
        html.append('</div>')
    return ''.join(html) + '</div>'

def _page_path(document, prefix=""):
    path = str(document.get("full_path") or document.get("slug") or "").strip("/")
    if not path:
        return None
    return "/" + prefix + quote(path, safe="/-_")


def _plural(number, one, few, many):
    noun = one if number % 10 == 1 and number % 100 != 11 else few if number % 10 in (2, 3, 4) and number % 100 not in (12, 13, 14) else many
    return f"{number} {noun}"


async def load_home_seasons(db):
    """Последние опубликованные сезоны; только цифры из публичных данных страниц."""
    result = []
    league = await db.kvn.find_one({"full_path": "kvn/vl-kvn", "status": "published"}, {"_id": 1})
    if league:
        pages = await db.kvn.find({"status": "published", "full_path": {"$regex": r"^/?kvn/vl-kvn/[^/]+$"}},
                                  {"slug": 1, "full_path": 1, "season_data": 1}).to_list(200)
        pages = [page for page in pages if isinstance((page.get("season_data") or {}).get("year"), int)]
        if pages:
            page = max(pages, key=lambda row: row["season_data"]["year"])
            season = page["season_data"]
            path = _page_path(page)
            teams = season.get("all_teams") or []
            stages = season.get("stages") or []
            games = sum(len(stage.get("games") or []) for stage in stages)
            summary = " · ".join([_plural(len(teams), "команда", "команды", "команд"), _plural(games, "игра", "игры", "игр")])
            links = ([{"label": "Участники", "path": path + "#p4-season-teams"}] if teams else [])
            if stages:
                first_anchor = "final" if re.match(r"^\s*финал(?:$|[\s.:-])", stages[0].get("name") or "", re.I) else "season-stage-1"
                links.append({"label": "Результаты", "path": path + "#" + first_anchor})
            links.append({"label": "Все сезоны", "path": "/kvn/vl-kvn"})
            result.append({"title": f"Высшая лига КВН · {season['year']}", "summary": summary, "path": path, "links": links})
    parent = await db.shows.find_one({"full_path": "zvezdy-ntv", "status": "published"}, {"_id": 1})
    if parent:
        pages = await db.shows.find({"status": "published", "full_path": {"$regex": r"^zvezdy-ntv/season[0-9]+$"}},
                                    {"slug": 1, "full_path": 1, "facts": 1, "modules": 1}).to_list(100)
        if pages:
            page = max(pages, key=lambda row: int(row["full_path"].rsplit("season", 1)[-1]))
            number = int(page["full_path"].rsplit("season", 1)[-1])
            path = _page_path(page, "shows/")
            count = (page.get("facts") or {}).get("Количество команд")
            count_match = re.match(r"^\s*([0-9]+)\s+(конкурсн\w+\s+команд\w*)\b", str(count or ""), re.I)
            summary = " ".join(count_match.groups()) if count_match else ""
            links = []
            for module in page.get("modules") or []:
                if not module.get("visible", True) or not module.get("id") or module.get("type") != "text_block":
                    continue
                title = (module.get("data") or {}).get("title") or module.get("title") or ""
                if not links and re.match(r"^Команды", title, re.I):
                    links.append({"label": "Участники", "path": path + "#section-" + quote(str(module["id"]), safe="-_")})
            links.extend([{"label": "Сезон", "path": path}, {"label": "Все сезоны", "path": "/shows/zvezdy-ntv"}])
            result.append({"title": f"Звёзды (НТВ) · {number}-й сезон", "summary": summary, "path": path,
                           "links": links})
    return result


def _visible_editorial_change(page, row):
    if _timestamp(row.get("at")) > datetime.now(timezone.utc).timestamp(): return False
    if not row.get("actor") or not row.get("proposal_id") or not row.get("change_id") or not _timestamp(row.get("at")):
        return False
    field = row.get("field", "")
    if row.get("old_value") == row.get("value"):
        return False
    modules = page.get("modules") or []
    if field.startswith("module."):
        parts = field.split(".")
        if len(parts) != 3:
            return False
        module = next((module for module in modules if str(module.get("id")) == parts[1] and module.get("visible", True)), None)
        if not module or parts[-1] != "content":
            return False
        current_text = plain_text(normalize_person_rich_text((module.get("data") or {}).get("content")))
        audited_text = plain_text(normalize_person_rich_text(row.get("value")))
        return bool(current_text and current_text == audited_text)
    if field.startswith("facts."):
        return any(module.get("type") == "facts_table" and module.get("visible", True) for module in modules) and (page.get("facts") or {}).get(field[6:]) == row.get("value")
    if field.startswith("bio."):
        # Bio-поля нельзя считать видимыми, если шаблон не показывает их явно.
        return any(module.get("type") == "bio" and module.get("visible", True) for module in modules) and (page.get("bio") or {}).get(field[4:]) == row.get("value")
    return False


async def load_recent_updates(db):
    # updated_at меняют также импорты/служебные операции. Подтверждение даёт только аудит принятой редакторской правки.
    pages = await db.people.find({"status": "published", "editorial_audit.0": {"$exists": True}},
                                 {"slug": 1, "title": 1, "name": 1, "modules": 1, "facts": 1, "bio": 1, "editorial_audit": 1}).sort("editorial_audit.at", -1).limit(100).to_list(100)
    result = []
    for page in pages:
        if not page.get("slug"):
            continue
        changes = [row for row in page.get("editorial_audit", []) if _visible_editorial_change(page, row)]
        if not changes:
            continue
        latest = max(changes, key=lambda row: _timestamp(row["at"]))
        result.append({"title": page.get("title") or page.get("name") or page["slug"], "kind": "Человек",
                       "path": "/people/" + quote(page["slug"], safe="-_"), "at": str(latest["at"])})
    return sorted(result, key=lambda row: _timestamp(row["at"]), reverse=True)[:4]


def _render_seasons(seasons):
    if not seasons:
        return ""
    html = ['<section class="hp-home-seasons" aria-label="Сезоны проектов" aria-roledescription="карусель"><div class="hp-home-season-slides">']
    for index, season in enumerate(seasons):
        hidden = " hidden" if index else ""
        html.append(f'<div class="hp-home-season-slide" role="group" aria-roledescription="слайд" aria-label="{index + 1} из {len(seasons)}" aria-hidden="{str(bool(index)).lower()}"{hidden}{" inert" if index else ""}>'
                    '<svg class="hp-home-season-icon" width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M8 21h8m-4-5v5M7 4h10v6a5 5 0 0 1-10 0V4Zm0 2H4v3a3 3 0 0 0 4 3m9-6h3v3a3 3 0 0 1-4 3"/></svg>'
                    f'<div class="hp-home-season-summary"><h2><a href="{escape(season["path"], quote=True)}">{escape(season["title"])}</a></h2><p>{escape(season["summary"])}</p></div>'
                    f'<nav aria-label="Разделы: {escape(season["title"], quote=True)}">' + ''.join(f'<a href="{escape(link["path"], quote=True)}">{escape(link["label"])}</a>' for link in season["links"]) + '</nav></div>')
    html.append('</div>')
    if len(seasons) > 1:
        html.append('<div class="hp-home-season-controls"><button type="button" aria-label="Предыдущий проект" disabled>‹</button><button type="button" aria-label="Приостановить смену проектов" disabled>Ⅱ</button><button type="button" aria-label="Следующий проект" disabled>›</button></div>')
    return ''.join(html) + '</section>'


def _render_recent_updates(items):
    if not items:
        return ""
    return '<section class="hp-p4-home-updates" aria-labelledby="p4-home-updates">' + _heading("p4-home-updates", "Недавно обновлено") + '<ul>' + ''.join(
        f'<li><span>{escape(item["kind"])}</span><a href="{escape(item["path"], quote=True)}">{escape(item["title"])}</a><time datetime="{escape(item["at"], quote=True)}">{_date(item["at"])}</time></li>' for item in items) + '</ul></section>'
