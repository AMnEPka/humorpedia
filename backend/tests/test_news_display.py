import asyncio
from unittest.mock import AsyncMock

import pytest

from services.news_display import news_display, publication_order, repeated_excerpt


def test_publication_dates_before_limits_and_stable_ties():
    convert, order = publication_order()
    assert convert["$addFields"]["_home_date"]["$convert"] == {
        "input": "$published_at", "to": "date", "onError": None, "onNull": None,
    }
    assert list(order["$sort"].items()) == [("_home_date", -1), ("_id", 1)]


@pytest.mark.parametrize("lead,body,duplicate", [
    ("Обзор игры", '<p><a href="/kvn">Обзор&nbsp;игры</a></p><p>Второй абзац</p>', True),
    ("Обзор игры", "<p>Первый абзац</p><ol><li>Итог</li></ol><p>ОБЗОР ИГРЫ</p>", True),
    ("Состав участников. В финале встретятся три команды…",
     "<p>Состав участников.</p><p>В финале встретятся <b>три команды</b> из разных городов.</p>", True),
    ("Итоги", "<p>Итоги пока неизвестны.</p>", False),
    ("В финале встретятся три команды.", "<p>В финале встретятся две команды.</p>", False),
])
def test_duplicate_lead(lead, body, duplicate):
    doc = {"excerpt": lead, "content": body}
    assert repeated_excerpt(doc) is duplicate
    assert doc["content"] == body and doc["excerpt"] == lead
    doc["modules"] = [{"type": "text_block", "data": {"content": body}, "visible": False}]
    assert not repeated_excerpt(doc)


def test_result_requires_an_exact_event():
    assert news_display({"slug": "bilety-na-final-kvn"})["result_link"]["href"].endswith("kvn-2024")
    assert not news_display({"slug": "final-vysshey-ligi-kvn-2026-23-dekabrya"})
    assert not news_display({"slug": "zimniy-kubok-kvn-2026"})


def test_native_result_and_lead_keep_body_and_links(monkeypatch):
    from services import public_html
    doc = {"slug": "bilety-na-final-kvn", "title": "Дата финала", "excerpt": "Обзор игры",
           "content": '<p><a href="/kvn">Обзор игры</a></p><p>Подробности</p>', "status": "published"}
    monkeypatch.setattr(public_html.LinkResolver, "resolve_document", AsyncMock())
    monkeypatch.setattr(public_html, "decorate_document", AsyncMock())
    page = asyncio.run(public_html.load_html_page("news", doc["slug"], document=doc,
                       site_origin="https://example.org", indexing_enabled=False, default_image_url="/media/pilot-share.png"))
    html = public_html.render_html_page(page).split("<article>")[1].split("</article>")[0]
    assert html.count("Обзор игры") == 1
    assert 'href="/kvn"' in html and "Подробности" in html and 'class="hp-news-outcome"' in html
