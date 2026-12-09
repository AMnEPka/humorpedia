"""R12b native driver/API contracts on a new UUID database, one event loop per client."""
import asyncio
import json
import os
import uuid
from datetime import date

import httpx
import pytest
from pymongo import AsyncMongoClient
from pymongo.errors import InvalidOperation

from utils import database

pytestmark = pytest.mark.skipif(os.environ.get("DATABASE_INTEGRATION") != "1", reason="Needs isolated MongoDB with DATABASE_INTEGRATION=1")


def test_native_aggregations_and_reopen_preserve_data(monkeypatch, tmp_path):
    name = "humorpedia_driver_test_" + uuid.uuid4().hex
    monkeypatch.setenv("DB_NAME", name)
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))

    async def check():
        assert database._client is None, "Previous test must close its client on its own loop"
        db = await database.get_db()
        assert isinstance(db.client, AsyncMongoClient)
        assert db.name == name and not await db.list_collection_names()
        old_client = db.client
        try:
            await db.people.insert_many([
                {"_id": "alpha", "title": "Альфа", "slug": "alpha", "status": "published", "full_path": "people/alpha"},
                {"_id": "beta", "title": "Бета", "slug": "beta", "status": "published"},
                {"_id": "hidden", "title": "Архив", "slug": "hidden", "status": "archived"},
            ])
            await db.articles.insert_many([
                {"_id": "article", "title": "Статья", "slug": "article", "status": "published"},
                {"_id": "archived", "title": "Архивная статья", "slug": "archived", "status": "archived"},
            ])
            await db.poll_votes.insert_many([
                {"poll_id": "poll", "option_id": "a"}, {"poll_id": "poll", "option_id": "a"},
                {"poll_id": "other", "option_id": "a"},
            ])
            await db.rating_votes.insert_many([
                {"entity_type": "person", "entity_id": "alpha", "score": 6},
                {"entity_type": "person", "entity_id": "alpha", "score": 8},
                {"entity_type": "person", "entity_id": "beta", "score": 2},
            ])
            from services.crud import list_alphabetical_content
            from services.polls import live_vote_counts
            from services.ratings import _new_votes_total
            query = {"status": "published"}
            result = await list_alphabetical_content("people", 0, 1, query, ["title"], availability_query=query)
            assert [item["_id"] for item in result["items"]] == ["alpha"]
            assert result["total"] == 2 and result["available_letters"] == ["А", "Б"]
            assert await live_vote_counts(db, "poll") == {"a": 2}
            assert await _new_votes_total(db, "person", "alpha") == (14.0, 2)
            from server import app
            from utils.auth import create_token
            await db.users.insert_one({"_id": "driver-admin", "role": "admin"})
            token, _ = create_token("driver-admin", "admin")
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                article = await client.get("/api/content/articles/random")
                assert article.status_code == 200 and article.json()["_id"] == "article"
                person = await client.get("/api/random/person?exclude_slug=beta")
                assert person.status_code == 200 and person.json()["_id"] == "alpha"
                assert person.json()["full_path"] == "people/alpha"
                response = await client.post("/api/mongo/aggregate", headers={"Authorization": "Bearer " + token},
                    json={"collection": "people", "pipeline": json.dumps([{"$match": {"status": "published"}}, {"$sort": {"_id": 1}}])})
                assert response.status_code == 200, response.text
                assert response.json()["count"] == 2
                assert [item["_id"] for item in json.loads(response.json()["data"])] == ["alpha", "beta"]
                invalid = await client.get("/api/tags?sort_by=invalid")
                assert invalid.status_code == 422
                valid = await client.get("/api/tags?sort_by=name")
                assert valid.status_code == 200
            await database.close_db()
            with pytest.raises(InvalidOperation):
                await old_client.admin.command("ping")
            reopened = await database.get_db()
            assert reopened.client is not old_client
            assert (await reopened.people.find_one({"_id": "alpha"}))["title"] == "Альфа"
        finally:
            cleanup = await database.get_db()
            assert cleanup.name == name and name.startswith("humorpedia_driver_test_")
            await cleanup.client.drop_database(name)
            await database.close_db()
    asyncio.run(check())


def _rotate_catalog(items, day):
    if not items:
        return items
    offset = day % len(items)
    return items[offset:] + items[:offset]


def test_daily_catalog_rotation_preserves_rank_groups_filters_and_pagination(monkeypatch):
    name = "humorpedia_catalog_test_" + uuid.uuid4().hex
    monkeypatch.setenv("DB_NAME", name)

    async def check():
        from services.crud import list_alphabetical_content

        assert database._client is None, "Previous test must close its client on its own loop"
        db = await database.get_db()
        try:
            assert db.name == name and not await db.list_collection_names()
            today = date(2026, 12, 9).toordinal()
            for collection in ("people", "shows"):
                for size in (0, 1, 2, 12, 13, 26):
                    documents = [{
                        "_id": f"{size}-{index:03}", "title": f"Альфа {index // 2:03}",
                        "views": str((size - index) // 3), "scenario": size,
                        "status": "published",
                    } for index in range(size)]
                    if documents:
                        await db[collection].insert_many(documents)
                    query = {"scenario": size, "status": "published"}
                    ranked = [item["_id"] for item in sorted(documents, key=lambda item: (
                        -float(item["views"]), item["title"], item["_id"],
                    ))]
                    orders = {}
                    for day in (0, 1, today, today + 1):
                        expected = [item for start in range(0, size, 12)
                                    for item in _rotate_catalog(ranked[start:start + 12], day)]
                        result = await list_alphabetical_content(collection, 0, 100, query, sort="popular", sort_day=day)
                        actual = [item["_id"] for item in result["items"]]
                        assert actual == expected
                        assert result["total"] == size
                        assert all(not any(key.startswith("_catalog_") or key.startswith("_alphabet_")
                                           for key in item) for item in result["items"])
                        orders[day] = actual
                        for page_size in (5, 12, 24):
                            pages = []
                            for skip in range(0, size, page_size):
                                page = await list_alphabetical_content(collection, skip, page_size, query, sort="popular", sort_day=day)
                                pages.extend(item["_id"] for item in page["items"])
                            assert pages == expected
                    if size >= 2:
                        assert orders[today][0] != orders[today + 1][0]
                    alphabetical = await list_alphabetical_content(collection, 0, 100, query)
                    assert [item["_id"] for item in alphabetical["items"]] == [item["_id"] for item in documents]

            finalists = [{"_id": f"priority-{index:02}", "title": f"Альфа {index:02}"} for index in range(14)]
            others = [{"_id": f"other-{index:02}", "title": f"Бета {index:02}", "views": 10000} for index in range(5)]
            await db.teams.insert_many(finalists + others)
            await db.participations.insert_many([{
                "team_id": item["_id"], "tournament_slug": "vl-kvn", "kind": "game", "stage_code": "1/2",
            } for item in finalists])
            finalist_ids = [item["_id"] for item in finalists]
            other_ids = [item["_id"] for item in others]
            for day in (today, today + 1):
                expected = _rotate_catalog(finalist_ids, day) + other_ids
                result = await list_alphabetical_content("teams", 0, 100, sort="kvn_popular", sort_day=day)
                assert [item["_id"] for item in result["items"]] == expected
                pages = []
                for skip in range(0, len(expected), 5):
                    page = await list_alphabetical_content("teams", skip, 5, sort="kvn_popular", sort_day=day)
                    pages.extend(item["_id"] for item in page["items"])
                assert pages == expected
                filtered = await list_alphabetical_content("teams", 0, 100, {"_id": {"$in": finalist_ids[:2] + other_ids}}, sort="kvn_popular", sort_day=day)
                assert [item["_id"] for item in filtered["items"]] == _rotate_catalog(finalist_ids[:2], day) + other_ids
        finally:
            assert db.name == name and name.startswith("humorpedia_catalog_test_")
            await db.client.drop_database(name)
            await database.close_db()

    asyncio.run(check())
