"""Безопасное чтение и HTML-представление источников только новостей."""
from html import escape
from pydantic import ValidationError
from models.news_source import NewsSource


def public_news_sources(values):
    if not isinstance(values, (list, tuple)):
        return []
    result = []
    for value in values:
        if not isinstance(value, dict):
            continue
        try:
            result.append(NewsSource.model_validate({"title": value.get("title"), "url": value.get("url")}).model_dump())
        except ValidationError:
            continue
    return result


def render_news_sources(sources):
    values = public_news_sources([{"title": title, "url": url} for title, url in sources])
    if not values:
        return ""
    def link(source, single=False):
        title = escape(source["title"], quote=True)
        label = f' title="{title}" aria-label="Источник: {title}"' if single else ""
        return f'<a href="{escape(source["url"], quote=True)}" target="_blank" rel="noopener noreferrer"{label}>{"Источник" if single else escape(source["title"])}</a>'
    if len(values) == 1:
        return '<div class="hp-news-sources">' + link(values[0], True) + '</div>'
    return f'<details class="hp-news-sources"><summary>Источники ({len(values)})</summary><div>' + ''.join(link(source) for source in values) + '</div></details>'
