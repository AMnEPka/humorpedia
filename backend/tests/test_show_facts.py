import asyncio
from datetime import datetime
from unittest.mock import AsyncMock

from services.show_facts import public_show_facts


def test_show_and_verified_seasons_are_linked_by_full_path_only():
    assert public_show_facts({"slug": "improv"})["Канал"] == "ТНТ"
    assert public_show_facts({"full_path": "improv/season1"})["Канал"] == "ТНТ"
    assert "Канал" not in public_show_facts({"full_path": "improv-teams/teams"})
    assert not public_show_facts({"slug": "improv", "parent_id": "other"})
    assert not public_show_facts({"full_path": "improv/unknown", "slug": "improv"})
    assert public_show_facts({"slug": "kontakti"})["Платформа"].startswith("YouTube")


def test_no_duplicate_fields_or_guessed_current_date():
    facts = {"Платформа": "Телеканал НТВ, VK Video", "Жанр": "Игра"}
    doc = {"full_path": "zvezdy-ntv/season3", "facts": facts, "updated_at": "invalid"}
    assert public_show_facts(doc) == {"Канал и платформа": "НТВ, VK Video", "Жанр": "Игра"}
    assert "Платформа" in facts and len(facts) == 2
    facts = {"Телеканал": "Другой", "Жанры": "Жанр редактора", "Актуально на": "01.12.2026"}
    assert public_show_facts({"slug": "improv", "facts": facts, "updated_at": "2026-12-16"}) == facts


def test_dates_are_in_moscow_time_for_mongo_and_iso_values():
    for value in [datetime(2026, 12, 15, 22), "2026-12-15T22:00:00Z", "2026-12-16T01:00:00+03:00"]:
        assert public_show_facts({"updated_at": value}) == {"Сведения обновлены": "16.12.2026"}


def test_admin_raw_and_native_html(monkeypatch):
    from routes import content_shows
    from services import public_html
    doc = {"title": "Импровизация", "slug": "improv", "updated_at": "2026-12-01", "status": "published"}
    monkeypatch.setattr(content_shows, "get_by_id_or_slug", AsyncMock(return_value=doc.copy()))
    monkeypatch.setattr(content_shows, "editor_can_view_archived", AsyncMock(return_value=True))
    assert asyncio.run(content_shows.get_show("improv", raw=True)) == doc
    monkeypatch.setattr(public_html.LinkResolver, "resolve_document", AsyncMock())
    monkeypatch.setattr(public_html, "decorate_document", AsyncMock())
    page = asyncio.run(public_html.load_html_page("shows", "improv", site_origin="https://example.org",
                       indexing_enabled=False, default_image_url="/media/pilot-share.png", document=doc))
    html = public_html.render_html_page(page)
    for value in ["ТНТ", "Жанр", "Сведения обновлены", "01.12.2026"]:
        assert value in html
