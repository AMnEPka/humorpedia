"""Опубликованные карточки и первый экран главной в общей геометрии P4."""
from datetime import datetime, timezone, timedelta
from html import escape
import random
import re

from services.homepage import CARD_FIELDS, COLLECTIONS, available_home_item
from services.html_text import safe_url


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


async def load_home_data(db, settings, *, read_feed, read_poll):
    result = {"settings": settings, "news": [], "articles": [], "random": [], "poll": None}
    for kind, limit in (("news", 12), ("articles", 6)):
        feed = settings[kind]
        if not feed["enabled"]:
            continue
        documents = feed.get("items", []) if feed["mode"] == "manual" else (
            await read_feed(db, kind, skip=0, limit=limit, status="published", sort="-published_at")
        ).get("items", [])
        items = [item for doc in documents if (item := _card(doc))]
        if feed["mode"] != "manual":
            if kind == "articles":
                items = sorted(items, key=lambda item: cover(item) == _placeholder(item))[:4]
            else:
                items.sort(key=lambda item: _timestamp(item.get("published_at")), reverse=True)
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
                count = await collection.count_documents(query)
                documents = await collection.find(query, CARD_FIELDS).skip(random.randrange(count) if count else 0).limit(1).to_list(1)
                document = documents[0] if documents else None
            if item := _card(document):
                result["random"].append([kind, item])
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


def render_home(data):
    settings = data["settings"]
    html = ['<div class="hp-p4-home">', f'<h1 class="sr-only">{escape(settings["title"])}</h1>']
    if settings["links"]:
        html.append('<nav class="hp-p4-home-quick-links" aria-label="Каталоги">' + ''.join(
            f'<a href="{escape(link["path"], quote=True)}">{escape(link["label"])}</a>' for link in settings["links"]) + '</nav>')
    if settings["news"]["enabled"] or settings["articles"]["enabled"]:
        single = " hp-p4-home-grid--single" if not (settings["news"]["enabled"] and settings["articles"]["enabled"]) else ""
        html.append(f'<div class="hp-p4-home-grid{single}">')
        for kind in ("news", "articles"):
            feed = settings[kind]
            if not feed["enabled"]:
                continue
            identity = "p4-home-" + kind
            html.append(f'<section aria-labelledby="{identity}">' + _heading(identity, feed["title"], "/" + kind, feed["more_label"]))
            if kind == "news":
                html.append(f'<ul class="hp-p4-news-list" data-mode="{feed["mode"]}">')
                for item in data[kind]:
                    mark = '<span role="img" aria-label="Важная новость" title="Важная новость" class="ms-1">🔥</span>' if item.get("important") is True else ""
                    html.append(f'<li><a href="/news/{escape(item["slug"], quote=True)}"><time datetime="{escape(str(item.get("published_at") or ""), quote=True)}">{_date(item.get("published_at"))}</time><strong>{escape(item.get("title") or "")}{mark}</strong></a></li>')
                html.append('</ul>' if data[kind] else '</ul><p>Нет новостей</p>')
            else:
                html.append('<div class="hp-p4-article-links">')
                for item in data[kind]:
                    excerpt = f'<p>{escape(item["excerpt"])}</p>' if item.get("excerpt") else ""
                    html.append(f'<a class="hp-p4-home-card" href="/articles/{escape(item["slug"], quote=True)}">{_image(item)}<div><h3>{escape(item.get("title") or "")}</h3>{excerpt}</div></a>')
                html.append('</div>' if data[kind] else '</div><p>Нет статей</p>')
            html.append('</section>')
        html.append('</div>')
    if settings["random_enabled"] and (data["random"] or data["poll"]):
        html.append('<section class="hp-p4-home-section" aria-labelledby="p4-home-random">' + _heading("p4-home-random", settings["random_title"]) + '<div class="hp-p4-home-random">')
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
                noun = "вопрос" if count % 10 == 1 and count % 100 != 11 else "вопроса" if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14) else "вопросов"
                label += f" · {count} {noun}"
            html.append(f'<a class="hp-p4-home-card hp-p4-home-card--{kind}" href="{escape(target, quote=True)}">{_image(item, kind)}<div><small>{escape(label)}</small><h3>{escape(item.get("title") or item.get("name") or "")}</h3></div></a>')
        html.append('</div></section>')
    return ''.join(html) + '</div>'
