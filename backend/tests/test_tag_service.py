"""Tag registry keeps different names when transliteration produces the same slug."""
import asyncio
import copy
import re
from types import SimpleNamespace

import pytest
from pymongo.errors import DuplicateKeyError

from services.tags import tag_service


class UniqueTagCollection:
    """Enforce the production unique name/slug indexes, including async races."""

    def __init__(self, rows=()):
        self.rows = copy.deepcopy(list(rows))

    async def find_one(self, query):
        await asyncio.sleep(0)
        for row in self.rows:
            if all((bool(re.search(value["$regex"], row[key], re.I)) if isinstance(value, dict)
                    else row.get(key) == value) for key, value in query.items()):
                return copy.deepcopy(row)
        return None

    async def insert_one(self, row):
        await asyncio.sleep(0)
        if any(existing["name"] == row["name"] or existing["slug"] == row["slug"] for existing in self.rows):
            raise DuplicateKeyError("unique name or slug")
        self.rows.append(copy.deepcopy(row))

    async def update_one(self, query, update):
        row = next(row for row in self.rows if row["_id"] == query["_id"])
        row["usage_count"] = row.get("usage_count", 0) + update["$inc"]["usage_count"]


def test_equal_transliteration_gets_free_stable_suffix_and_preserves_registered_name():
    collection = UniqueTagCollection([
        {"_id": "old", "name": "Иван Иванов", "slug": "ivan-ivanov", "usage_count": 1},
        {"_id": "reserved", "name": "Отдельная метка", "slug": "ivan-ivanov-2", "usage_count": 1},
    ])
    db = SimpleNamespace(tags=collection)

    async def scenario():
        await tag_service.sync_tags(["Ivan Ivanov"], db=db)
        mapping = {row["name"]: row["slug"] for row in collection.rows}
        assert mapping["Иван Иванов"] == "ivan-ivanov"
        assert mapping["Ivan Ivanov"] == "ivan-ivanov-3"
        await tag_service.sync_tags(["Ivan Ivanov", "ИВАН ИВАНОВ"], db=db)
        assert {row["name"]: row["slug"] for row in collection.rows} == mapping

    asyncio.run(scenario())


def test_concurrent_different_names_with_same_slug_are_both_registered():
    collection = UniqueTagCollection()
    db = SimpleNamespace(tags=collection)
    asyncio.run(_concurrent_sync(db, "Иван Иванов", "Ivan Ivanov"))
    assert {row["name"] for row in collection.rows} == {"Иван Иванов", "Ivan Ivanov"}
    assert {row["slug"] for row in collection.rows} == {"ivan-ivanov", "ivan-ivanov-2"}


async def _concurrent_sync(db, left, right):
    await asyncio.gather(tag_service.sync_tags([left], db=db), tag_service.sync_tags([right], db=db))


def test_concurrent_same_name_is_registered_once_including_case_variant():
    collection = UniqueTagCollection()
    db = SimpleNamespace(tags=collection)
    asyncio.run(_concurrent_sync(db, "Иван Иванов", "ИВАН ИВАНОВ"))
    assert len(collection.rows) == 1
    assert collection.rows[0]["usage_count"] == 2


def test_delayed_case_variant_rechecks_name_before_choosing_later_suffix():
    collection = UniqueTagCollection([
        {"_id": "old", "name": "Другая метка", "slug": "ivan-ivanov", "usage_count": 1},
    ])
    original_find, original_insert = collection.find_one, collection.insert_one

    async def scenario():
        inserted = asyncio.Event()

        async def find(query):
            if query.get("slug") == "ivan-ivanov" and asyncio.current_task().get_name() == "delayed":
                await inserted.wait()
            return await original_find(query)

        async def insert(row):
            await original_insert(row)
            inserted.set()

        collection.find_one, collection.insert_one = find, insert
        db = SimpleNamespace(tags=collection)
        first = asyncio.create_task(tag_service.sync_tags(["Иван Иванов"], db=db), name="first")
        second = asyncio.create_task(tag_service.sync_tags(["ИВАН ИВАНОВ"], db=db), name="delayed")
        await asyncio.gather(first, second)

    asyncio.run(scenario())
    assert len(collection.rows) == 2
    assert collection.rows[1]["slug"] == "ivan-ivanov-2"
    assert collection.rows[1]["usage_count"] == 2


@pytest.mark.parametrize("error", [RuntimeError("offline"), DuplicateKeyError("unrelated unique index")])
def test_non_slug_insert_failures_are_not_silently_discarded(error):
    collection = UniqueTagCollection()

    async def fail(_row):
        raise error

    collection.insert_one = fail
    with pytest.raises(type(error), match=str(error)):
        asyncio.run(tag_service.sync_tags(["Иван Иванов"], db=SimpleNamespace(tags=collection)))
