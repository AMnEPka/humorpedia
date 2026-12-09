"""R12b native driver/API contracts on a new UUID database, one event loop per client."""
import asyncio
import json
import os
import uuid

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


def test_catalog_shuffle_preserves_full_lists_filters_and_pagination(monkeypatch):
    name = "humorpedia_catalog_test_" + uuid.uuid4().hex
    monkeypatch.setenv("DB_NAME", name)

    async def check():
        from services.crud import list_alphabetical_content

        assert database._client is None, "Previous test must close its client on its own loop"
        db = await database.get_db()
        try:
            assert db.name == name and not await db.list_collection_names()

            async def ids(collection, query, slot, skip=0, limit=100, sort="popular"):
                result = await list_alphabetical_content(
                    collection, skip, limit, query, sort=sort, shuffle_slot=slot,
                )
                assert all(not any(key.startswith("_catalog_") or key.startswith("_alphabet_")
                                   for key in item) for item in result["items"])
                return [item["_id"] for item in result["items"]]

            for collection in ("people", "shows"):
                for size in (0, 1, 2, 12, 13, 26):
                    view_values = [None, -5, "broken", "9", "1", {"invalid": True}, 1e100]
                    documents = [{
                        "_id": f"{size}-{index:03}", "title": f"Альфа {index // 2:03}",
                        "views": view_values[index % len(view_values)], "scenario": size,
                        "status": "published",
                    } for index in range(size)]
                    if documents:
                        await db[collection].insert_many(documents)
                    query = {"scenario": size, "status": "published"}
                    expected_set = {item["_id"] for item in documents}
                    orders = {}
                    for slot in (10, 11):
                        actual = await ids(collection, query, slot)
                        assert set(actual) == expected_set and len(actual) == size
                        assert await ids(collection, query, slot) == actual
                        result = await list_alphabetical_content(collection, 0, 100, query, sort="popular", shuffle_slot=slot)
                        assert result["total"] == size
                        orders[slot] = actual
                        for page_size in (5, 12, 24):
                            pages = []
                            for skip in range(0, size, page_size):
                                page = await ids(collection, query, slot, skip=skip, limit=page_size)
                                assert set(page).isdisjoint(pages)
                                pages.extend(page)
                            assert pages == actual
                        selected = expected_set.intersection(item["_id"] for item in documents[::2])
                        filtered_query = {**query, "_id": {"$in": sorted(selected)}}
                        assert await ids(collection, filtered_query, slot) == [item for item in actual if item in selected]
                    if size >= 12:
                        assert orders[10] != orders[11]
                        assert orders[10][-12:] != orders[11][-12:]
                    if size == 26:
                        lower_half = {item["_id"] for item in documents[13:]}
                        assert lower_half.intersection(orders[10][:12] + orders[11][:12])
                    alphabetical = [item["_id"] for item in documents]
                    assert await ids(collection, query, 10, sort=None) == alphabetical
                    assert await ids(collection, query, 11, sort=None) == alphabetical

            finalists = [{"_id": f"priority-{index:02}", "title": f"Альфа {index:02}"} for index in range(14)]
            others = [{"_id": f"other-{index:02}", "title": f"Бета {index:02}", "views": 10000} for index in range(15)]
            await db.teams.insert_many(finalists + others)
            await db.participations.insert_many([{
                "team_id": item["_id"], "tournament_slug": "vl-kvn", "kind": "game", "stage_code": "1/2",
            } for item in finalists])
            finalist_ids = {item["_id"] for item in finalists}
            other_ids = {item["_id"] for item in others}
            orders = {}
            for slot in (10, 11):
                actual = await ids("teams", {}, slot, sort="kvn_popular")
                assert set(actual) == finalist_ids | other_ids
                assert len(actual) == len(finalists) + len(others)
                assert await ids("teams", {}, slot, sort="kvn_popular") == actual
                orders[slot] = actual
                pages = []
                for skip in range(0, len(actual), 5):
                    page = await ids("teams", {}, slot, skip=skip, limit=5, sort="kvn_popular")
                    assert set(page).isdisjoint(pages)
                    pages.extend(page)
                assert pages == actual
                selected = set(sorted(finalist_ids)[:2]) | other_ids
                filtered = await ids("teams", {"_id": {"$in": sorted(selected)}}, slot, sort="kvn_popular")
                assert filtered == [item for item in actual if item in selected]
            assert [item for item in orders[10] if item in finalist_ids] != [item for item in orders[11] if item in finalist_ids]
            assert [item for item in orders[10] if item in other_ids] != [item for item in orders[11] if item in other_ids]
            alphabetical = [item["_id"] for item in finalists + others]
            assert await ids("teams", {}, 10, sort=None) == alphabetical
            assert await ids("teams", {}, 11, sort=None) == alphabetical
        finally:
            assert db.name == name and name.startswith("humorpedia_catalog_test_")
            await db.client.drop_database(name)
            await database.close_db()

    asyncio.run(check())
