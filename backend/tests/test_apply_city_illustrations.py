"""Offline guard tests; no live DB, HTTP, or media-volume writes."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "apply_city_illustrations.py"
if not SCRIPT.exists():
    SCRIPT = Path(__file__).with_name("apply_city_illustrations.py")
spec = importlib.util.spec_from_file_location("city_migration", SCRIPT)
if spec is not None and SCRIPT.exists():
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
else:
    migration = None


def digest(data):
    return hashlib.sha256(data).hexdigest()


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(migration, "Migration CLI must exist")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.roots = {name: Path(self.temp.name) / name for name in ("images", "imported", "uploads")}
        for root in self.roots.values():
            root.mkdir()
        self.old = b"old photograph bytes"
        self.new = b"RIFF\x04\x00\x00\x00WEBPnew illustration"
        self.row = {"slug": "moscow", "title": "Москва", "file": "moscow.webp",
                    "sha256": digest(self.new), "old_file": "moskva.jpg", "old_sha256": digest(self.old)}
        self.manifest = {"cities": [self.row]}
        self.put("images", "city/moskva.jpg", self.old)
        self.put("uploads", "city-illustrations/moscow.webp", self.new)
        self.doc = {"_id": "id-moscow", "slug": "moscow", "name": "Москва",
                    "poster": {"url": "/images/city/moskva.jpg", "thumbnail": "/images/city/moskva.jpg",
                               "alt": "Авторское описание", "caption": "Подпись"},
                    "modules": [{"data": {"content": "Сохранить текст"}}], "views": 123}

    def put(self, root, relative, data):
        path = self.roots[root] / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def inventory(self):
        return migration.inventory_old_files(self.manifest["cities"], self.roots)

    def test_manifest_rejects_unsafe_paths_and_missing_old_digest(self):
        migration.validate_manifest(self.manifest, expected_count=1)
        for key, value in (("file", "../moscow.webp"), ("old_file", "../moskva.jpg"),
                           ("old_sha256", None), ("sha256", "bad")):
            manifest = copy.deepcopy(self.manifest)
            manifest["cities"][0][key] = value
            with self.assertRaises(migration.MigrationError, msg=key):
                migration.validate_manifest(manifest, expected_count=1)

    def test_manifest_requires_56_by_default_and_unique_slugs(self):
        with self.assertRaises(migration.MigrationError):
            migration.validate_manifest(self.manifest)
        with self.assertRaises(migration.MigrationError):
            migration.validate_manifest({"cities": [self.row, self.row]}, expected_count=2)

    def test_exact_duplicates_and_legacy_aliases_are_reported_without_values(self):
        self.put("imported", "assets/project_files/img/people/copy.jpg", self.old)
        self.put("uploads", "renamed.png", self.old)
        self.put("images", "different.jpg", b"different bytes")
        files = self.inventory()
        self.assertEqual(len(files), 3)
        documents = {"articles": [{"_id": "article-id", "content":
                     '<img src="https://humorpedia.ru/assets/project_files/img/people/copy.jpg?x=1"> PRIVATE_TEXT'}]}
        refs = migration.find_references(documents, files)
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0]["url"], "/assets/project_files/img/people/copy.jpg")
        self.assertNotIn("PRIVATE_TEXT", json.dumps(refs))

    def test_poster_plan_preserves_other_fields_and_replays(self):
        original = copy.deepcopy(self.doc)
        plan = migration.plan_cities(self.manifest["cities"], [self.doc], self.inventory())
        self.assertEqual(self.doc, original)
        after = plan[0]["after"]
        self.assertEqual(after["url"], "/uploads/city-illustrations/moscow.webp")
        self.assertEqual(after["thumbnail"], after["url"])
        self.assertEqual(after["alt"], original["poster"]["alt"])
        self.assertEqual(after["caption"], original["poster"]["caption"])
        self.doc["poster"] = after
        replay = migration.plan_cities(self.manifest["cities"], [self.doc], self.inventory())
        self.assertEqual(replay[0]["state"], "already-applied")

    def test_missing_nullable_poster_and_unreferenced_old_file(self):
        for present in (True, False):
            doc = copy.deepcopy(self.doc)
            if present:
                doc["poster"] = None
            else:
                del doc["poster"]
            row = {**self.row, "old_referenced": False}
            plan = migration.plan_cities([row], [doc], self.inventory())
            guard = migration.poster_guard(plan[0])
            self.assertEqual(guard["poster"], {"$eq": None, "$exists": True} if present else {"$exists": False})
        row = {**self.row, "old_file": None, "old_sha256": None}
        migration.validate_manifest({"cities": [row]}, expected_count=1)

    def test_unexpected_editorial_poster_is_not_overwritten(self):
        self.doc["poster"]["url"] = "/uploads/unexpected.jpg"
        with self.assertRaises(migration.MigrationError):
            migration.plan_cities([self.row], [self.doc], self.inventory())

    def test_imported_alias_cannot_hide_wrong_bytes_in_images_volume(self):
        self.put("imported", "images/city/moskva.jpg", self.old)
        self.put("images", "city/moskva.jpg", b"unexpected replacement")
        with self.assertRaises(migration.MigrationError):
            migration.plan_cities([self.row], [self.doc], self.inventory())

    def test_unreferenced_original_still_requires_expected_old_hash_before_apply(self):
        self.doc["poster"] = None
        row = {**self.row, "old_referenced": False, "old_sha256": "f" * 64}
        with self.assertRaises(migration.MigrationError):
            migration.plan_cities([row], [self.doc], [])

    def test_new_file_hash_and_webp_header_are_required(self):
        migration.check_new_files([self.row], self.roots["uploads"])
        self.put("uploads", "city-illustrations/moscow.webp", b"not webp")
        row = {**self.row, "sha256": digest(b"not webp")}
        with self.assertRaises(migration.MigrationError):
            migration.check_new_files([row], self.roots["uploads"])

    def test_purge_plan_excludes_independently_referenced_duplicate(self):
        self.put("imported", "assets/project_files/img/people/copy.jpg", self.old)
        files = self.inventory()
        plans = migration.plan_cities([self.row], [self.doc], files)
        documents = {"cities": [self.doc], "articles": [{"_id": "a", "content":
                    '<img src="/assets/project_files/img/people/copy.jpg">'}]}
        projected = migration.project_city_posters(documents, plans)
        refs = migration.find_references(projected, files)
        purge = migration.make_purge_plan("manifest-hash", "db", files, refs)
        self.assertEqual([f["path"] for f in purge["files"]], ["city/moskva.jpg"])
        self.assertEqual(len(purge["blocked"]), 1)
        self.assertEqual(documents["cities"][0]["poster"]["url"], "/images/city/moskva.jpg")

    def test_purge_rejects_unknown_hash_or_traversal_and_rechecks_refs(self):
        files = self.inventory()
        plan = migration.make_purge_plan("m", "db", files, [])
        migration.validate_purge_plan(plan, "m", "db", [self.row], self.roots, [])
        for key, value in (("path", "../escape.jpg"), ("sha256", "f" * 64)):
            changed = copy.deepcopy(plan)
            changed["files"][0][key] = value
            with self.assertRaises(migration.MigrationError):
                migration.validate_purge_plan(changed, "m", "db", [self.row], self.roots, [])
        refs = migration.find_references({"news": [{"_id": "n", "content": "/images/city/moskva.jpg"}]}, files)
        with self.assertRaises(migration.MigrationError):
            migration.validate_purge_plan(plan, "m", "db", [self.row], self.roots, refs)

    def test_purge_rejects_empty_or_truncated_canonical_plan(self):
        row2 = {**self.row, "slug": "murmansk", "file": "murmansk.webp", "title": "Мурманск",
                "old_file": "murmansk.jpg", "old_sha256": digest(b"second old photograph"),
                "old_referenced": False}
        self.put("images", "city/murmansk.jpg", b"second old photograph")
        rows = [self.row, row2]
        files = migration.inventory_old_files(rows, self.roots)
        plan = migration.make_purge_plan("m", "db", files, [])
        for count in (0, 1):
            truncated = {**plan, "files": plan["files"][:count]}
            with self.assertRaises(migration.MigrationError):
                migration.validate_purge_plan(truncated, "m", "db", rows, self.roots, [])

    def test_purge_rejects_omitted_duplicate_even_when_canonical_is_present(self):
        self.put("uploads", "old-copy.jpg", self.old)
        plan = migration.make_purge_plan("m", "db", self.inventory(), [])
        plan["files"] = [entry for entry in plan["files"] if entry["root"] != "uploads"]
        with self.assertRaises(migration.MigrationError):
            migration.validate_purge_plan(plan, "m", "db", [self.row], self.roots, [])

    def test_purge_rejects_blocked_and_accepts_full_replay_after_absence(self):
        plan = migration.make_purge_plan("m", "db", self.inventory(), [])
        blocked = {**plan, "blocked": [plan["files"][0]]}
        with self.assertRaises(migration.MigrationError):
            migration.validate_purge_plan(blocked, "m", "db", [self.row], self.roots, [])
        self.roots["images"].joinpath("city/moskva.jpg").unlink()
        migration.validate_purge_plan(plan, "m", "db", [self.row], self.roots, [])
        migration.require_no_old_files([self.row], self.roots)
        self.put("uploads", "late-old-copy.jpg", self.old)
        with self.assertRaises(migration.MigrationError):
            migration.require_no_old_files([self.row], self.roots)

    def test_media_variant_is_projected_and_blocks_purge(self):
        self.assertIn("variants", migration.CONTENT_FIELDS["media"])
        documents = {"media": [{"_id": "media-id", "variants": {"large": {
            "url": "/images/city/moskva.jpg"}}}]}
        refs = migration.find_references(documents, self.inventory())
        self.assertEqual(refs[0]["field"], "variants.large.url")
        plan = migration.make_purge_plan("m", "db", self.inventory(), refs)
        self.assertEqual(len(plan["blocked"]), 1)

    def test_reference_query_alias_encoding_and_html_are_normalized(self):
        files = self.inventory()
        content = r'<img src="https:\/\/humorpedia.ru\/images\/city\/moskva.jpg?x=1&amp;y=2">'
        refs = migration.find_references({"news": [{"_id": "n", "content": content}]}, files)
        self.assertEqual(refs[0]["url"], "/images/city/moskva.jpg")
        encoded = '<img src="%2Fimages%2Fcity%2Fmoskva.jpg">'
        self.assertEqual(len(migration.find_references({"news": [{"_id": "n", "content": encoded}]}, files)), 1)

    def test_encoded_space_in_duplicate_filename_cannot_evade_reference_guard(self):
        self.put("uploads", "old photo.jpg", self.old)
        refs = migration.find_references({"articles": [{"_id": "a", "content":
                    '<img src="/uploads/old%20photo.jpg">'}]}, self.inventory())
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0]["url"], "/uploads/old photo.jpg")

    def test_guarded_update_does_not_replace_document(self):
        class Cities:
            def __init__(inner):
                inner.update = None
            async def update_one(inner, guard, update):
                inner.update = update
                return type("Result", (), {"matched_count": 1})()
        class DB:
            cities = Cities()
            cache_meta = None
        plan = migration.plan_cities([self.row], [self.doc], self.inventory())
        coroutine = migration.apply_posters(DB, plan)
        # Every fake operation completes synchronously; do not create Windows
        # event-loop sockets in this offline unit test.
        with self.assertRaises(StopIteration):
            coroutine.send(None)
        self.assertEqual(set(DB.cities.update), {"$set"})
        self.assertEqual(set(DB.cities.update["$set"]), {"poster"})

    def test_public_collection_allowlist_excludes_auth_and_pii(self):
        forbidden = {"users", "comments", "correction_suggestions", "rating_votes", "poll_votes", "source_import_jobs"}
        self.assertFalse(forbidden.intersection(migration.CONTENT_FIELDS))
        self.assertNotIn("uploaded_by", migration.CONTENT_FIELDS["media"])

    def test_http_checks_exact_asset_bytes_with_proxy_disabled(self):
        from email.message import Message
        import io
        plan = migration.plan_cities([self.row], [self.doc], self.inventory())
        document = {**self.doc, "poster": plan[0]["after"]}
        class Response(io.BytesIO):
            status = 200
            headers = Message()
        Response.headers["Content-Type"] = "image/webp"
        class Opener:
            def __init__(inner):
                inner.urls = []
            def open(inner, url, timeout):
                inner.urls.append(url)
                return Response(json.dumps(document).encode() if "/api/cities/" in url else self.new)
        opener = Opener()
        with patch.object(migration, "build_opener", return_value=opener) as build:
            checked = migration.verify_http([self.row], plan, "http://127.0.0.1:8001")
            self.assertEqual(build.call_args.args[0].proxies, {})
            self.assertEqual(checked[0]["sha256"], self.row["sha256"])
            self.assertIn("increment_views=false", opener.urls[0])
        with patch.object(migration, "build_opener", return_value=opener):
            bad = {**self.row, "sha256": "f" * 64}
            with self.assertRaises(migration.MigrationError):
                migration.verify_http([bad], plan, "http://127.0.0.1:8001")

    def test_concurrent_poster_change_fails_CAS(self):
        class Cities:
            async def update_one(inner, guard, update):
                return type("Result", (), {"matched_count": 0})()
        class DB:
            cities = Cities()
        plan = migration.plan_cities([self.row], [self.doc], self.inventory())
        with self.assertRaises(migration.MigrationError):
            migration.apply_posters(DB, plan).send(None)


if __name__ == "__main__":
    unittest.main()
