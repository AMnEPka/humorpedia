"""Контракт главной: опубликованные сезоны, ручной выбор и подтверждённые правки."""
import asyncio
import re
from copy import deepcopy
from unittest.mock import AsyncMock

from models.homepage import HomepageSettings
from services.public_home import load_home_data, load_home_seasons, load_recent_updates, render_home


def field(document, path):
    current = document
    for part in path.split("."):
        if isinstance(current, list) and part.isdigit():
            current = current[int(part)] if int(part) < len(current) else None
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def matches(document, query):
    for key, expected in query.items():
        if key == "$and":
            if not all(matches(document, condition) for condition in expected): return False
            continue
        value = field(document, key)
        if isinstance(expected, dict):
            if "$not" in expected and re.search(expected["$not"]["$regex"], str(value or "")): return False
            if "$ne" in expected and value == expected["$ne"]: return False
            if "$regex" in expected and not re.search(expected["$regex"], str(value or "")): return False
            if "$exists" in expected and (value is not None) != expected["$exists"]: return False
        elif value != expected:
            return False
    return True


class Cursor:
    def __init__(self, documents): self.documents = documents
    def sort(self, *args): return self
    def skip(self, count): self.documents = self.documents[count:]; return self
    def limit(self, count): self.documents = self.documents[:count]; return self
    async def to_list(self, count): return deepcopy(self.documents[:count])


class Collection:
    def __init__(self, documents=()): self.documents = list(documents)
    def find(self, query, *args): return Cursor([row for row in self.documents if matches(row, query)])
    async def find_one(self, query, *args): return next((deepcopy(row) for row in self.documents if matches(row, query)), None)
    async def count_documents(self, query): return sum(matches(row, query) for row in self.documents)


class Database(dict):
    def __getitem__(self, key): return super().get(key, Collection())
    def __getattr__(self, key): return self[key]


def settings():
    data = HomepageSettings().model_dump()
    data["random_enabled"] = False
    return data


def test_automatic_feeds_are_compact_but_manual_order_and_size_survive():
    rows = [{"slug": f"n{i}", "title": str(i), "published_at": f"2026-12-0{i + 1}"} for i in range(5)]
    articles = [{"slug": "placeholder", "title": "Без фото"}, *[{"slug": f"a{i}", "title": str(i), "cover_image": f"/images/{i}.jpg"} for i in range(4)]]
    feed = AsyncMock(side_effect=[{"items": rows}, {"items": articles}])
    data = asyncio.run(load_home_data(Database(), settings(), read_feed=feed, read_poll=AsyncMock()))
    assert [row["slug"] for row in data["news"]] == ["n4", "n3", "n2", "n1", "n0"]
    assert [row["slug"] for row in data["articles"]] == ["a0", "a1"]
    manual = settings()
    manual["news"].update(mode="manual", items=rows)
    manual["articles"].update(mode="manual", items=articles)
    manual_data = asyncio.run(load_home_data(Database(), manual, read_feed=AsyncMock(), read_poll=AsyncMock()))
    assert [row["slug"] for row in manual_data["news"]] == [row["slug"] for row in rows]
    assert len(manual_data["articles"]) == len(articles)
    assert "items" not in manual_data["settings"]["articles"]


def test_latest_published_seasons_use_real_counts_and_existing_links():
    db = Database(kvn=Collection([
        {"full_path": "kvn/vl-kvn", "status": "published"},
        {"full_path": "kvn/vl-kvn/vl-2025", "status": "published", "season_data": {"year": 2025}},
        {"full_path": "kvn/vl-kvn/vl-2026", "status": "published", "season_data": {"year": 2026, "all_teams": ["a", "b"], "stages": [{"name": "Финал", "games": [{}]}]}},
        {"full_path": "kvn/vl-kvn/vl-2027", "status": "draft", "season_data": {"year": 2027}},
    ]), shows=Collection([
        {"full_path": "zvezdy-ntv", "status": "published"},
        {"full_path": "zvezdy-ntv/season2", "status": "published"},
        {"full_path": "zvezdy-ntv/season3", "status": "published", "facts": {"Количество команд": "11 конкурсных команд и специальный гость «Камызяки»", "Количество эфиров": "не подтверждено"}, "modules": [{"id": "teams-id", "type": "text_block", "title": "Команды третьего сезона", "visible": True}]},
        {"full_path": "zvezdy-ntv/season4", "status": "draft"},
    ]))
    result = asyncio.run(load_home_seasons(db))
    assert result[0]["title"] == "Высшая лига КВН · 2026"
    assert result[0]["summary"] == "2 команды · 1 игра"
    assert result[0]["links"][1]["path"].endswith("#final")
    assert result[1]["title"] == "Звёзды (НТВ) · 3-й сезон"
    assert result[1]["summary"] == "11 конкурсных команд"
    assert result[1]["links"][0]["path"] == "/shows/zvezdy-ntv/season3#section-teams-id"
    assert "не подтверждено" not in str(result)
    db.kvn.documents[0]["status"] = "draft"
    db.shows.documents[0]["status"] = "draft"
    assert asyncio.run(load_home_seasons(db)) == []


def test_legacy_editorial_audit_does_not_approve_a_homepage_entry():
    db = Database(people=Collection([{"slug": "person", "title": "Человек", "status": "published",
        "editorial_audit": [{"actor": "editor", "proposal_id": "p", "change_id": "c", "at": "2026-09-28T10:00:00Z", "field": "module.m.content", "old_value": "старое", "value": "новое"}],
        "modules": [{"id": "m", "type": "text_block", "visible": True, "data": {"content": "новое"}}]}]))
    assert asyncio.run(load_recent_updates(db)) == []


def test_shuffle_avoids_current_card_and_restore_rechecks_publication():
    config = settings()
    config.update(random_enabled=True, cards=[{"kind": "person", "mode": "auto", "enabled": True}, {"kind": "quiz", "mode": "manual", "enabled": True, "item": {"slug": "fixed", "title": "Ручной"}}])
    people = [{"slug": "old", "status": "published"}, {"slug": "next", "status": "published"}, {"slug": "hidden", "status": "draft"}]
    db = Database(people=Collection(people))
    feed = AsyncMock(return_value={"items": []})
    async def load(**options): return await load_home_data(db, config, read_feed=feed, read_poll=AsyncMock(), **options)
    shuffled = asyncio.run(load(exclude_random={"person": "old", "quiz": "fixed"}))
    assert shuffled["random"][0][1]["slug"] == "next"
    assert shuffled["random"][1][1]["slug"] == "fixed"
    restored = asyncio.run(load(prefer_random={"person": "old"}))
    assert restored["random"][0][1]["slug"] == "old"
    assert asyncio.run(load(prefer_random={"person": "hidden"}))["random"][0][1]["slug"] != "hidden"
    db.people.documents = people[:1]
    assert asyncio.run(load(exclude_random={"person": "old"}))["random"][0][1]["slug"] == "old"


def test_native_order_dates_and_empty_updates_match_the_public_contract():
    config = settings()
    config.update(random_enabled=True, cards=[{"kind": "quiz", "mode": "auto", "enabled": True}])
    data = {"settings": config, "seasons": [], "news": [{"slug": "news", "title": "Новость", "published_at": "2026-12-08T10:00:00Z"}],
            "articles": [{"slug": "article", "title": "Статья", "published_at": "2026-12-07T10:00:00Z"}], "random": [["quiz", {"slug": "quiz", "title": "Квиз"}]], "poll": None, "recent_updates": []}
    html = render_home(data)
    assert html.index('id="p4-home-random"') < html.index('id="p4-home-news"') < html.index('id="p4-home-articles"')
    assert 'datetime="2026-12-07T10:00:00Z">07.12.2026</time>' in html
    assert "Недавно обновлено" not in html
    data["recent_updates"] = [{"title": "Правка", "kind": "Человек", "path": "/people/edit", "at": "2026-09-28T10:00:00Z"}]
    html = render_home(data)
    assert html.index('id="p4-home-updates"') > html.index('id="p4-home-articles"')
    assert "28.09.2026" in html


def test_home_data_route_is_never_browser_cached(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routes import homepage as routes
    from services import public_home

    monkeypatch.setattr(routes, "get_db", AsyncMock(return_value=Database()))
    monkeypatch.setattr(routes, "public_homepage", AsyncMock(return_value={}))
    reader = AsyncMock(return_value={"settings": {}, "random": []})
    monkeypatch.setattr(public_home, "load_home_data", reader)
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")
    response = TestClient(app).get("/api/homepage/data", params={"prefer": "person:seen", "exclude": "quiz:old"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert reader.call_args.kwargs["prefer_random"] == {"person": "seen"}
    assert reader.call_args.kwargs["exclude_random"] == {"quiz": "old"}


def test_module_audit_compares_nonempty_visible_text_not_html_formatting():
    from services.public_home import _visible_editorial_change

    row = {"actor": "editor", "proposal_id": "p", "change_id": "c", "at": "2026-09-28", "field": "module.m.content", "old_value": "старое", "value": '<p>Текст&nbsp; <b>правки</b></p>'}
    page = {"modules": [{"id": "m", "visible": True, "data": {"content": '<div>Текст правки</div>'}}]}
    assert _visible_editorial_change(page, row)
    page["modules"][0]["data"]["content"] = '<p>Другой текст</p>'
    assert not _visible_editorial_change(page, row)
    page["modules"][0]["data"]["content"] = row["value"] = '<script>hidden()</script>'
    assert not _visible_editorial_change(page, row)


def test_automatic_show_uses_roots_and_prefers_real_covers_with_safe_fallbacks(monkeypatch):
    from services import public_home

    monkeypatch.setattr(public_home.random, "randrange", lambda count: 0)
    config = settings()
    config.update(random_enabled=True, cards=[{"kind": "show", "mode": "auto", "enabled": True}, {"kind": "quiz", "mode": "auto", "enabled": True}])
    db = Database(shows=Collection([
        {"slug": "season", "full_path": "a/season", "status": "published", "poster": "/images/season.jpg"},
        {"slug": "no-photo", "full_path": "no-photo", "status": "published"},
        {"slug": "with-photo", "full_path": "with-photo", "status": "published", "poster": "/images/show.jpg"},
    ]), quizzes=Collection([
        {"slug": "placeholder", "status": "published", "cover_image": "/media/imported/images/pattern/1.jpg"},
        {"slug": "real-cover", "status": "published", "cover_image": {"url": "/images/quiz.jpg"}},
    ]))
    async def load(**options): return await load_home_data(db, config, read_feed=AsyncMock(return_value={"items": []}), read_poll=AsyncMock(), **options)
    data = asyncio.run(load(prefer_random={"show": "a/season"}))
    assert data["random"][0][1]["slug"] == "with-photo"
    assert data["random"][1][1]["slug"] == "real-cover"
    db.shows.documents = db.shows.documents[:1]
    assert asyncio.run(load(prefer_random={"show": "a/season"}))["random"][0][1]["full_path"] == "a/season"
    config["cards"][0].update(mode="manual", item={"slug": "manual-season", "full_path": "show/manual-season"})
    assert asyncio.run(load())["random"][0][1]["full_path"] == "show/manual-season"


def test_public_defaults_start_with_person_but_editorial_order_is_preserved():
    from services.homepage import public_homepage

    db = Database()
    assert asyncio.run(public_homepage(db))["cards"][0]["kind"] == "person"
    db["site_settings"] = Collection([{"_id": "homepage", "cards": [{"kind": "team"}, {"kind": "person"}]}])
    assert [card["kind"] for card in asyncio.run(public_homepage(db))["cards"]] == ["team", "person"]


def test_home_news_sorts_publication_dates_before_limit_without_changing_catalog_reads(monkeypatch):
    from services import public_reads
    from services.public_home import _timestamp

    documents = [{"_id": f"n{index:02}", "slug": f"news-{index}", "status": "published", "published_at": f"2026-12-{index + 1:02}T10:00:00Z", "created_at": "2099-01-01" if index == 0 else "2000-01-01"} for index in range(12)]
    documents += [{"_id": "tie-a", "slug": "tie-a", "status": "published", "published_at": "2026-12-12T13:00:00+03:00"}, {"_id": "draft", "slug": "draft", "status": "draft", "published_at": "2099-01-01"}]
    seen = []
    class NewsCollection:
        async def aggregate(self, pipeline):
            seen.append(pipeline)
            assert list(pipeline[2]["$sort"].items()) == [("_home_date", -1), ("_id", 1)]
            assert pipeline[1]["$addFields"]["_home_date"]["$convert"]["to"] == "date"
            assert pipeline[3] == {"$limit": 10}
            rows = sorted((row for row in documents if row["status"] == "published"), key=lambda row: (-_timestamp(row["published_at"]), row["_id"]))[:10]
            return Cursor(rows)
    db = Database(news=NewsCollection())
    result = asyncio.run(public_reads.invoke_public_read(db, "news", homepage=True, limit=10))
    assert len(result["items"]) == 10
    assert [row["_id"] for row in result["items"][:2]] == ["n11", "tie-a"]
    assert "n00" not in [row["_id"] for row in result["items"]]
    async def ordinary_news(limit=20): return {"items": [], "limit": limit}
    monkeypatch.setattr(public_reads, "readers", lambda: {"news": ordinary_news})
    assert asyncio.run(public_reads.invoke_public_read(db, "news", limit=7))["limit"] == 7
    assert len(seen) == 1


def test_home_auto_news_payload_caps_at_ten_and_manual_selection_stays_complete():
    config = settings()
    rows = [{"slug": f"n{i}", "title": f"Новость {i}", "published_at": f"2026-12-{i + 1:02}"} for i in range(12)]
    reader = AsyncMock(side_effect=[{"items": rows}, {"items": []}])
    data = asyncio.run(load_home_data(Database(), config, read_feed=reader, read_poll=AsyncMock()))
    assert len(data["news"]) == 10
    assert reader.call_args_list[0].kwargs["homepage"] is True
    config["news"].update(mode="manual", items=rows)
    config["articles"]["enabled"] = False
    manual = asyncio.run(load_home_data(Database(), config, read_feed=AsyncMock(), read_poll=AsyncMock()))
    assert [row["slug"] for row in manual["news"]] == [row["slug"] for row in rows]
    html = render_home(manual)
    assert html.count('<li><a href="/news/') == 12
    assert 'data-mode="manual"' in html and ' hidden' not in html


def test_native_sidebar_wraps_articles_then_update_cards_with_type_and_date_header():
    config = settings()
    data = {"settings": config, "news": [{"slug": "n", "title": "Новость"}], "articles": [{"slug": "a", "title": "Статья"}], "random": [], "poll": None,
            "recent_updates": [{"kind": "КВН", "title": str(index), "path": f"/kvn/{index}", "at": "2026-12-06T10:00:00Z", "reason": "Уточнены сведения"} for index in range(3)]}
    html = render_home(data)
    right = html.index('<div class="hp-home-editorial-right">')
    assert html.index('id="p4-home-news"') < right < html.index('id="p4-home-articles"') < html.index('id="p4-home-updates"')
    assert '<ul class="hp-home-update-cards">' in html
    assert html.count('class="hp-home-update-kind"') == 3
    assert html.count('class="hp-home-update-text"') == 3
    assert html.count('Уточнены сведения') == 3


def test_native_important_news_keeps_the_last_word_with_its_accessible_mark():
    from services.public_home import _news_title
    html = _news_title({"title": "«Негоден» — чемпионы Высшей лиги КВН 2025!", "important": True})
    assert '<span class="hp-home-news-ending">2025!&nbsp;' in html
    assert 'aria-label="Важная новость"' in html and html.count('🔥') == 1
    assert 'hp-home-news-ending' not in _news_title({"title": "Обычная новость", "important": False})
