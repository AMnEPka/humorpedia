"""Isolated standard-library tests. No MongoDB, network, backend imports or files in the project."""
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4


spec = importlib.util.spec_from_file_location("editorial_queue_under_test", Path(__file__).with_name("editorial_queue.py"))
queue = importlib.util.module_from_spec(spec)
spec.loader.exec_module(queue)


def value(document, key):
    return queue.state(document, key)


def matches(document, query):
    for key, wanted in query.items():
        if key == "$or":
            if not any(matches(document, part) for part in wanted):
                return False
            continue
        actual = value(document, key)
        if isinstance(wanted, dict) and any(k.startswith("$") for k in wanted):
            if "$exists" in wanted and actual["exists"] != wanted["$exists"]:
                return False
            if "$eq" in wanted and actual.get("value") != wanted["$eq"]:
                return False
            if "$in" in wanted and actual.get("value") not in wanted["$in"]:
                return False
            if "$ne" in wanted and actual["exists"] and actual["value"] == wanted["$ne"]:
                return False
        elif not actual["exists"] or actual["value"] != wanted:
            return False
    return True


def assign(document, key, item, *, remove=False):
    parts = key.split(".")
    for part in parts[:-1]:
        document = document[int(part)] if isinstance(document, list) else document.setdefault(part, {})
    key = int(parts[-1]) if isinstance(document, list) else parts[-1]
    if remove:
        document.pop(key, None)
    else:
        document[key] = deepcopy(item)


class Cursor:
    def __init__(self, rows):
        self.rows = rows

    def limit(self, length):
        self.rows = self.rows[:length]
        return self

    async def to_list(self, length):
        return deepcopy(self.rows[:length] if length is not None else self.rows)


class Collection:
    def __init__(self, db, name, rows=()):
        self.db, self.name, self.rows = db, name, deepcopy(list(rows))
        self.indexes = {"slug_1": {"key": [("slug", 1)], "unique": True}}
        self.hook = None

    async def find_one(self, query):
        return next((deepcopy(row) for row in self.rows if matches(row, query)), None)

    def find(self, query):
        return Cursor([row for row in self.rows if matches(row, query)])

    async def index_information(self):
        return deepcopy(self.indexes)

    async def insert_one(self, document):
        if any(row["_id"] == document["_id"] for row in self.rows):
            raise RuntimeError("duplicate ID")
        if self.name == "news" and any(row.get("slug") == document["slug"] for row in self.rows):
            raise RuntimeError("duplicate slug")
        self.db.writes.append((self.name, "insert"))
        self.rows.append(deepcopy(document))
        return SimpleNamespace(inserted_id=document["_id"])

    async def update_one(self, query, operation, upsert=False):
        if self.hook:
            hook, self.hook = self.hook, None
            hook(self, query, operation)
        for row in self.rows:
            if not matches(row, query):
                continue
            before = deepcopy(row)
            for key, item in operation.get("$set", {}).items():
                assign(row, key, item)
            for key in operation.get("$unset", {}):
                assign(row, key, None, remove=True)
            for key, item in operation.get("$inc", {}).items():
                assign(row, key, value(row, key).get("value", 0) + item)
            self.db.writes.append((self.name, "update"))
            return SimpleNamespace(matched_count=1, modified_count=int(before != row))
        if upsert:
            row = deepcopy(query)
            row.update(operation.get("$set", {}))
            row.update(operation.get("$inc", {}))
            self.rows.append(row)
            self.db.writes.append((self.name, "upsert"))
            return SimpleNamespace(matched_count=0, modified_count=0, upserted_id=row.get("_id"))
        return SimpleNamespace(matched_count=0, modified_count=0)


class Database:
    name = "editorial_test"

    def __init__(self, **collections):
        self.writes = []
        self.collections = {key: Collection(self, key, rows) for key, rows in collections.items()}

    def __getitem__(self, name):
        if name not in self.collections:
            self.collections[name] = Collection(self, name)
        return self.collections[name]

    def __getattr__(self, name):
        return self[name]


def update(identity=None, slug="sample", collection="news", field="excerpt", before="old", after="new"):
    return {"op": "update", "collection": collection, "id": {"type": "string", "value": identity or str(uuid4())},
            "slug": slug, "before": {field: {"exists": True, "value": before}},
            "after": {field: {"exists": True, "value": after}}}


def package(*changes):
    return {"schema": 1, "id": str(uuid4()), "target_db": Database.name, "changes": list(changes), "media": []}


def document(change, **extras):
    doc = {"_id": change["id"]["value"], "slug": change["slug"], "status": "published",
           "updated_at": "2026-12-17T11:00:00+00:00", "title": "Public page", "views": 987,
           "created_by": "private-user", "editorial_audit": [{"private": "never journal this"}]}
    for field, entry in change["before"].items():
        if entry["exists"]:
            assign(doc, field, entry["value"])
    doc.update(extras)
    return doc


class QueueTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {"DB_NAME": Database.name}, clear=False)
        self.environment.start()
        self.override = os.environ.pop("EDITORIAL_QUEUE_TARGET_DB", None)

    def tearDown(self):
        self.environment.stop()

    async def test_plan_and_verify_without_journal_are_read_only(self):
        change = update()
        db = Database(news=[document(change)])
        data = package(change)
        self.assertEqual((await queue.run(db, data, "plan"))["status"], "ready")
        self.assertEqual(db.writes, [])
        db.news.rows[0]["excerpt"] = "new"
        self.assertEqual((await queue.run(db, data, "verify"))["status"], "verified")
        self.assertEqual(db.writes, [])
        self.assertEqual(db[queue.JOURNAL].rows, [])

    async def test_apply_is_idempotent_and_preserves_unlisted_private_fields(self):
        change = update()
        original = document(change, published_at="2020-01-01T00:00:00+00:00", modules=[{"private": "unchanged"}])
        db, data = Database(news=[original]), package(change)
        self.assertEqual((await queue.run(db, data, "apply"))["status"], "applied")
        actual = db.news.rows[0]
        self.assertEqual(actual, {**original, "excerpt": "new", "updated_at": actual["updated_at"]})
        self.assertGreater(actual["updated_at"], original["updated_at"])
        journal_text = repr(db[queue.JOURNAL].rows)
        for private in ("private-user", "never journal this", "views", "editorial_audit"):
            self.assertNotIn(private, journal_text)
        writes = deepcopy(db.writes)
        await queue.run(db, data, "apply")
        await queue.run(db, data, "verify")
        self.assertEqual(db.writes, writes)
        self.assertEqual(db.cache_meta.rows[0]["v"], 1)

    async def test_reused_package_id_and_later_edit_are_rejected(self):
        change, db = update(), Database()
        db.news.rows.append(document(change))
        data = package(change)
        await queue.run(db, data, "apply")
        altered = deepcopy(data)
        altered["changes"][0]["after"]["excerpt"]["value"] = "replacement"
        with self.assertRaises(queue.QueueError):
            await queue.run(db, altered, "apply")
        db.news.rows[0]["excerpt"] = "editor's newer text"
        before = deepcopy(db.writes)
        with self.assertRaises(queue.QueueError):
            await queue.run(db, data, "apply")
        self.assertEqual(db.writes, before)

    async def test_entire_package_conflict_is_checked_before_any_write(self):
        first, second = update(), update(slug="second")
        db = Database(news=[document(first), document(second, excerpt="changed")])
        with self.assertRaises(queue.QueueError):
            await queue.run(db, package(first, second), "apply")
        self.assertEqual(db.writes, [])

    async def test_cas_catches_race_and_preserves_other_editor(self):
        change = update()
        db = Database(news=[document(change)])
        def race(collection, query, operation):
            collection.rows[0].update(excerpt="another editor", updated_at="2027-01-01T00:00:00+00:00")
        db.news.hook = race
        with self.assertRaises(queue.QueueError):
            await queue.run(db, package(change), "apply")
        self.assertEqual(db.news.rows[0]["excerpt"], "another editor")
        self.assertEqual(db[queue.JOURNAL].rows[0]["status"], "error")

    async def test_partial_failure_can_retry_identical_package_and_invalidate_cache(self):
        first, second = update(), update(slug="second")
        db = Database(news=[document(first), document(second)])
        original_update = db.news.update_one
        calls = 0
        async def fail_second(query, operation, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("transient storage error")
            return await original_update(query, operation, **kwargs)
        db.news.update_one = fail_second
        data = package(first, second)
        with self.assertRaises(RuntimeError):
            await queue.run(db, data, "apply")
        self.assertEqual(db.news.rows[0]["excerpt"], "new")
        self.assertEqual(db.news.rows[1]["excerpt"], "old")
        self.assertEqual(db.cache_meta.rows[0]["v"], 1)
        await queue.run(db, data, "apply")
        self.assertEqual(db.news.rows[1]["excerpt"], "new")
        self.assertEqual(db[queue.JOURNAL].rows[0]["status"], "applied")

    async def test_cache_failure_is_not_reported_as_success_and_can_retry(self):
        change = update()
        db = Database(news=[document(change)])
        def fail(*args):
            raise RuntimeError("cache unavailable")
        db.cache_meta.hook = fail
        data = package(change)
        with self.assertRaises(RuntimeError):
            await queue.run(db, data, "apply")
        await queue.run(db, data, "apply")
        self.assertEqual(db[queue.JOURNAL].rows[0]["status"], "applied")

    async def test_missing_and_null_are_different_and_can_revoke_without_overwrite(self):
        change = update()
        change["before"]["excerpt"] = {"exists": False}
        change["after"]["excerpt"] = {"exists": True, "value": None}
        db = Database(news=[document(change)])
        await queue.run(db, package(change), "apply")
        self.assertIn("excerpt", db.news.rows[0])
        reverse = deepcopy(change)
        reverse["before"], reverse["after"] = change["after"], change["before"]
        await queue.run(db, package(reverse), "apply")
        self.assertNotIn("excerpt", db.news.rows[0])

    async def test_unsafe_fields_collections_identity_and_wrong_db_never_write(self):
        cases = []
        for collection in ("users", "admins", "seasons", "participations", "site_settings"):
            cases.append(package(update(collection=collection)))
        for field in ("status", "slug", "_id", "published_at", "created_at", "updated_at", "created_by", "views", "season_data", "$set", "facts.$where"):
            cases.append(package(update(field=field)))
        for modify in (lambda x: x.update(target_db="humorpedia"), lambda x: x.update(command="echo bad"),
                       lambda x: x["changes"][0].update(slug="../news"),
                       lambda x: x["changes"][0]["id"].update(value="not-an-id")):
            item = package(update())
            modify(item)
            cases.append(item)
        for data in cases:
            with self.subTest(data=data):
                db = Database()
                with self.assertRaises((ValueError, TypeError)):
                    await queue.run(db, data, "apply")
                self.assertEqual(db.writes, [])

    async def test_unpublished_season_and_hidden_module_are_blocked(self):
        for extras in ({"status": "draft"}, {"excluded": True}, {"hidden": True},
                       {"season_data": {"year": 2026}}, {"season_data": {}}, {"page_format": "season"}, {"_write_claim": {"token": "private"}}):
            change = update()
            db = Database(news=[document(change, **extras)])
            with self.assertRaises(queue.QueueError):
                await queue.run(db, package(change), "apply")
            self.assertEqual(db.writes, [])
        change = update(field="modules.0.data.content")
        doc = document(change)
        doc["modules"] = [{"id": str(uuid4()), "type": "text_block", "visible": False, "data": {"content": "old"}}]
        change["module_ids"] = {"0": doc["modules"][0]["id"]}
        db = Database(news=[doc])
        with self.assertRaises(queue.QueueError):
            await queue.run(db, package(change), "apply")
        self.assertEqual(db.writes, [])

    async def test_parent_draft_and_missing_show_block_published_child(self):
        change = update(collection="shows", field="description")
        parent = str(uuid4())
        db = Database(shows=[document(change, parent_id=parent), {"_id": parent, "status": "draft"}])
        with self.assertRaises(queue.QueueError):
            await queue.run(db, package(change), "apply")
        self.assertEqual(db.writes, [])
        change = update(collection="teams", field="description")
        db = Database(teams=[document(change, show_id=parent)])
        with self.assertRaises(queue.QueueError):
            await queue.run(db, package(change), "apply")

    async def test_bad_source_and_markup_links_fail_without_normalization(self):
        for url in ("https:example.org", "https:///example.org", "javascript:alert(1)", "//external.org", "https://user:pw@example.org", "https://example.org\\x"):
            change = update(field="sources", before=[], after=[{"title": "Source", "url": url}])
            db = Database(news=[document(change)])
            with self.assertRaises(queue.QueueError):
                await queue.run(db, package(change), "apply")
            self.assertEqual(db.writes, [])
        url = "https://example.org/path?b=2&a=1#Part"
        change = update(field="sources", before=[], after=[{"title": "Source", "url": url}])
        db = Database(news=[document(change)])
        await queue.run(db, package(change), "apply")
        self.assertEqual(db.news.rows[0]["sources"][0]["url"], url)

    async def test_new_media_must_match_immutable_file_hash_size_and_signature(self):
        image = b"\x89PNG\r\n\x1a\n" + b"test payload"
        digest = sha256(image).hexdigest()
        href = f"/uploads/editorial/{digest}.png"
        change = update(field="cover_image", before=None, after={"url": href})
        data = package(change)
        data["media"] = [{"href": href, "sha256": digest, "size": len(image)}]
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {"EDITORIAL_QUEUE_MEDIA_ROOT": temp}):
            file = Path(temp) / f"{digest}.png"
            file.write_bytes(image)
            db = Database(news=[document(change)])
            await queue.run(db, data, "apply")
            file.write_bytes(image[:-1] + b"X")
            with self.assertRaises(queue.QueueError):
                await queue.run(db, data, "verify")
            file.write_bytes(image)
            no_manifest = package(change)
            with self.assertRaises(queue.QueueError):
                await queue.run(Database(news=[document(change)]), no_manifest, "apply")
        for href in ("/uploads/editorial/../bad.png", f"/uploads/editorial/{digest}.svg", "https://example.org/photo.png"):
            change = update(field="cover_image", before=None, after={"url": href})
            with self.assertRaises(queue.QueueError):
                await queue.run(Database(news=[document(change)]), package(change), "apply")

    async def test_new_news_insert_requires_unique_index_and_is_idempotent(self):
        change = {"op": "insert", "collection": "news", "id": {"type": "string", "value": str(uuid4())}, "slug": "new-news", "before": None,
                  "after": {"title": "Published news", "status": "published", "published_at": "2026-12-17T12:00:00+03:00", "content": "<p>Editorial text</p>"}}
        data, db = package(change), Database()
        self.assertEqual((await queue.run(db, data, "plan"))["pending"], 1)
        self.assertEqual(db.writes, [])
        await queue.run(db, data, "apply")
        await queue.run(db, data, "apply")
        self.assertEqual(len(db.news.rows), 1)
        self.assertEqual(db.news.rows[0]["published_at"], change["after"]["published_at"])
        self.assertEqual(db.news.rows[0]["content_type"], "news")
        await queue.run(db, data, "verify")
        db = Database()
        db.news.indexes = {}
        with self.assertRaises(queue.QueueError):
            await queue.run(db, data, "apply")
        self.assertEqual(db.writes, [])
        collision = deepcopy(change["after"])
        collision.update(_id=str(uuid4()), slug=change["slug"])
        db = Database(news=[collision])
        with self.assertRaises(queue.QueueError):
            await queue.run(db, data, "apply")

    async def test_datetime_version_is_used_exactly_for_cas(self):
        change = update()
        stored = datetime(2026, 12, 17, tzinfo=timezone.utc)
        db = Database(news=[document(change, updated_at=stored)])
        await queue.run(db, package(change), "apply")
        self.assertEqual(db.news.rows[0]["excerpt"], "new")

    async def test_objectid_is_not_queried_as_string(self):
        class ObjectId:
            def __init__(self, text):
                self.text = text
            def __eq__(self, other):
                return type(self) is type(other) and self.text == other.text
        change = update()
        change["id"] = {"type": "objectid", "value": "69689b6886d41cb5cb0aa853"}
        doc = document(change)
        doc["_id"] = ObjectId(change["id"]["value"])
        db = Database(news=[doc])
        with patch.dict(sys.modules, {"bson": SimpleNamespace(ObjectId=ObjectId)}):
            await queue.run(db, package(change), "apply")
        self.assertEqual(db.news.rows[0]["excerpt"], "new")

    async def test_applying_package_never_steals_live_or_crashed_claim(self):
        change = update()
        data, db = package(change), Database(news=[document(change)])
        digest = queue.validate(data, db)
        db[queue.JOURNAL].rows.append({"_id": data["id"], "digest": digest, "status": "applying", "token": "other",
                                      "entries": [{"state": "before", "version": {"exists": True, "value": "old"}}]})
        with self.assertRaises(queue.QueueError):
            await queue.run(db, data, "apply")
        self.assertEqual(db.writes, [])

    async def test_visible_text_leaf_pins_module_identity_and_preserves_siblings(self):
        change = update(field="modules.0.data.content")
        module_id = str(uuid4())
        change["module_ids"] = {"0": module_id}
        doc = document(update(identity=change["id"]["value"]))
        doc["modules"] = [{"id": module_id, "type": "text_block", "visible": True,
                           "data": {"title": "Section", "content": "old"}},
                          {"id": str(uuid4()), "type": "text_block", "visible": False, "data": {"content": "private draft"}}]
        db = Database(news=[doc])
        await queue.run(db, package(change), "apply")
        self.assertEqual(db.news.rows[0]["modules"][0]["data"], {"title": "Section", "content": "new"})
        self.assertEqual(db.news.rows[0]["modules"][1], doc["modules"][1])
        self.assertNotIn("private draft", repr(db[queue.JOURNAL].rows))
        db = Database(news=[doc])
        db.news.rows[0]["modules"][0]["id"] = str(uuid4())
        with self.assertRaises(queue.QueueError):
            await queue.run(db, package(change), "apply")
        self.assertEqual(db.writes, [])

    async def test_retry_after_data_write_before_journal_completion(self):
        change = update()
        data, db = package(change), Database(news=[document(change)])
        original = db[queue.JOURNAL].update_one
        failed = False
        async def fail_completion(query, operation, **kwargs):
            nonlocal failed
            entry = operation.get("$set", {}).get("entries.0", {})
            if entry.get("state") == "written" and not failed:
                failed = True
                raise RuntimeError("journal unavailable after write")
            return await original(query, operation, **kwargs)
        db[queue.JOURNAL].update_one = fail_completion
        with self.assertRaises(RuntimeError):
            await queue.run(db, data, "apply")
        self.assertEqual(db.news.rows[0]["excerpt"], "new")
        self.assertEqual(db[queue.JOURNAL].rows[0]["entries"][0]["state"], "before")
        version = db.news.rows[0]["updated_at"]
        await queue.run(db, data, "apply")
        self.assertEqual(db.news.rows[0]["updated_at"], version)
        self.assertEqual(db[queue.JOURNAL].rows[0]["status"], "applied")

    async def test_retry_after_failed_cas_uses_fresh_monotonic_version(self):
        change = update()
        data, db = package(change), Database(news=[document(change)])
        def unrelated_edit(collection, query, operation):
            collection.rows[0]["views"] += 1
            collection.rows[0]["updated_at"] = "2035-01-01T00:00:00+00:00"
        db.news.hook = unrelated_edit
        with self.assertRaises(queue.QueueError):
            await queue.run(db, data, "apply")
        await queue.run(db, data, "apply")
        self.assertGreater(db.news.rows[0]["updated_at"], "2035-01-01T00:00:00+00:00")
        self.assertEqual(db.news.rows[0]["views"], 988)

    async def test_module_and_insert_payloads_cannot_smuggle_private_or_service_fields(self):
        for kind in ("participants", "team_members", "quiz_questions", "poll"):
            module = {"id": str(uuid4()), "type": kind, "data": {}}
            change = update(field="modules", before=[], after=[module])
            with self.assertRaises(queue.QueueError):
                await queue.run(Database(news=[document(change)]), package(change), "apply")
        base = {"op": "insert", "collection": "news", "id": {"type": "string", "value": str(uuid4())}, "slug": "new-news", "before": None,
                "after": {"title": "News", "status": "published", "published_at": "2026-12-17T12:00:00+03:00", "content": "News"}}
        for key in ("created_by", "old_id", "views", "editorial_audit", "page_package_id", "password"):
            change = deepcopy(base)
            change["after"][key] = "private"
            db = Database()
            with self.assertRaises(queue.QueueError):
                await queue.run(db, package(change), "apply")
            self.assertEqual(db.writes, [])

    async def test_no_database_guard_means_no_writes(self):
        change = update()
        db = Database(news=[document(change)])
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(queue.QueueError):
                await queue.run(db, package(change), "apply")
        self.assertEqual(db.writes, [])

    async def test_duplicate_new_news_slugs_are_rejected_before_first_write(self):
        change = {"op": "insert", "collection": "news", "id": {"type": "string", "value": str(uuid4())}, "slug": "new-news", "before": None,
                  "after": {"title": "News", "status": "published", "published_at": "2026-12-17T12:00:00+03:00", "content": "News"}}
        second = deepcopy(change)
        second["id"]["value"] = str(uuid4())
        db = Database()
        with self.assertRaises(queue.QueueError):
            await queue.run(db, package(change, second), "apply")
        self.assertEqual(db.writes, [])

    async def test_cas_also_checks_a_new_projection_claim_without_timestamp_change(self):
        change = update()
        db = Database(news=[document(change)])
        def claim(collection, query, operation):
            collection.rows[0]["_season_write_claim"] = {"token": "other writer"}
        db.news.hook = claim
        with self.assertRaises(queue.QueueError):
            await queue.run(db, package(change), "apply")
        self.assertEqual(db.news.rows[0]["excerpt"], "old")


if __name__ == "__main__":
    unittest.main()
