"""Isolated release guard tests: no network, Docker, or private backup data."""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tarfile
import tempfile
import unittest
from unittest import mock

import daily_release as release
import daily_publish as publish
import daily_switch as switch


BACKUP_GIT = "57903be8d26254185f289b43f632ae03c14f1a9b"
TARGET_GIT = "6e7cef4996e20c81921c230eb2c904072ae3c21d"
NOW = datetime(2026, 12, 9, 4, 30, tzinfo=timezone.utc)


def attestation():
    return {
        "schema": 1,
        "date_msk": "2026-12-09",
        "status": "verified",
        "finished_utc": "2026-12-09T06:44:55.046166+03:00",
        "verified_utc": "2026-12-09T04:25:00Z",
        "git": BACKUP_GIT,
        "receipt_sha256": "b" * 64,
        "manifest_sha256": "c" * 64,
    }


def workflow_run(**changes):
    value = {
        "path": ".github/workflows/tests.yml",
        "head_branch": "main",
        "event": "push",
        "head_sha": TARGET_GIT,
        "status": "completed",
        "conclusion": "success",
        "id": 12345,
        "run_number": 100,
    }
    value.update(changes)
    return value


class BackupAttestationTests(unittest.TestCase):
    def test_today_verified_backup_accepts_older_application_git_and_offset(self):
        value = attestation()
        self.assertNotEqual(value["git"], TARGET_GIT)
        self.assertEqual(release.validate_backup_attestation(value, NOW), value)

    def test_moscow_day_can_start_on_previous_utc_date(self):
        value = attestation()
        value.update(finished_utc="2026-12-08T21:05:00Z", verified_utc="2026-12-08T21:15:00Z")
        now = datetime(2026, 12, 8, 21, 30, tzinfo=timezone.utc)
        self.assertEqual(release.validate_backup_attestation(value, now), value)

    def test_invalid_or_stale_attestation_is_rejected(self):
        cases = [
            ("yesterday", {"date_msk": "2026-12-08"}),
            ("future_day", {"date_msk": "2026-12-10"}),
            ("unverified", {"status": "incomplete"}),
            ("unknown_schema", {"schema": 2}),
            ("invalid_git", {"git": "main"}),
            ("short_receipt_hash", {"receipt_sha256": "b" * 63}),
            ("nonhex_manifest_hash", {"manifest_sha256": "z" * 64}),
            ("naive_finish", {"finished_utc": "2026-12-09T06:44:55"}),
            ("naive_verification", {"verified_utc": "2026-12-09T04:25:00"}),
            ("finish_previous_moscow_day", {"finished_utc": "2026-12-08T20:59:59Z"}),
            ("finish_after_verification", {"finished_utc": "2026-12-09T04:26:00Z"}),
            ("verification_in_future", {"verified_utc": "2026-12-09T04:31:01Z"}),
            ("verification_previous_moscow_day", {"verified_utc": "2026-12-08T20:59:59Z"}),
            ("invalid_timestamp", {"finished_utc": "not-a-timestamp"}),
            ("extra_untrusted_flag", {"skip_checks": True}),
        ]
        for label, changes in cases:
            with self.subTest(label=label):
                value = attestation()
                value.update(changes)
                with self.assertRaises(ValueError):
                    release.validate_backup_attestation(value, NOW)

    def test_missing_required_evidence_is_rejected(self):
        for name in attestation():
            with self.subTest(missing=name):
                value = attestation()
                del value[name]
                with self.assertRaises(ValueError):
                    release.validate_backup_attestation(value, NOW)

    def test_verification_within_documented_clock_skew_is_accepted(self):
        value = attestation()
        value["verified_utc"] = "2026-12-09T04:31:00Z"
        self.assertEqual(release.validate_backup_attestation(value, NOW), value)


class WorkflowGateTests(unittest.TestCase):
    def test_exact_successful_main_push_is_selected(self):
        result = release.select_run([workflow_run()], TARGET_GIT)
        self.assertEqual(result["id"], 12345)
        self.assertEqual(result["head_sha"], TARGET_GIT)

    def test_wrong_scope_cannot_authorize_production_release(self):
        cases = [
            {"path": ".github/workflows/other.yml"},
            {"head_branch": "codex/feature"},
            {"event": "pull_request"},
            {"head_sha": BACKUP_GIT},
            {"id": "12345"},
        ]
        for changes in cases:
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    release.select_run([workflow_run(**changes)], TARGET_GIT)

    def test_empty_and_unfinished_or_failed_workflow_fail_closed(self):
        cases = [
            [],
            [workflow_run(status="in_progress", conclusion=None)],
            [workflow_run(conclusion="failure")],
            [workflow_run(conclusion="cancelled")],
            [workflow_run(conclusion="skipped")],
        ]
        for runs in cases:
            with self.subTest(runs=runs):
                with self.assertRaises(ValueError):
                    release.select_run(runs, TARGET_GIT)

    def test_latest_exact_run_wins_independently_of_api_order(self):
        older = workflow_run(id=100, run_number=99)
        newest = workflow_run(id=200, run_number=101)
        unrelated = workflow_run(id=300, run_number=200, head_sha=BACKUP_GIT, conclusion="failure")
        for runs in ([newest, unrelated, older], [older, unrelated, newest]):
            with self.subTest(order=[row["id"] for row in runs]):
                self.assertEqual(release.select_run(runs, TARGET_GIT)["id"], 200)

    def test_latest_failed_rerun_blocks_prior_success(self):
        older = workflow_run()
        latest = workflow_run(id=12346, run_number=101, conclusion="failure")
        with self.assertRaises(ValueError):
            release.select_run([older, latest], TARGET_GIT)


class PublisherPackageTests(unittest.TestCase):
    def test_candidate_keeps_the_existing_build_config_and_old_chunk(self):
        def build(files):
            hashes = {name: publish.sha256(data) for name, data in files.items()}
            return {**files, publish.MANIFEST: json.dumps({
                "schema_version": 1, "files": hashes, "release_id": publish.canonical(hashes),
            }).encode()}

        old = build({"index.html": b"previous shell", "config.js": b"stage config", "assets/old.js": b"old"})
        new = build({"index.html": b"new shell", "config.js": b"CI config", "assets/new.js": b"new"})
        ci_id, release_id, previous_id = publish.merged_build(new, old)
        self.assertEqual(new["config.js"], old["config.js"])
        self.assertEqual(new["assets/old.js"], b"old")
        self.assertNotEqual(ci_id, release_id)
        self.assertEqual(publish.verified_build(old)["release_id"], previous_id)
        self.assertEqual(publish.verified_build(new)["release_id"], release_id)

    def test_archive_is_readable_and_identical_across_order_and_wall_clock_changes(self):
        contents = {"backend/routes/search.py": b"first line\r\nsecond line\n", "build/страница.html": "<title>Тест</title>\n".encode()}
        with mock.patch.object(publish.gzip.time, "time", return_value=100):
            first = publish.pack_bytes(contents)
        with mock.patch.object(publish.gzip.time, "time", return_value=200):
            second = publish.pack_bytes(dict(reversed(list(contents.items()))))
        self.assertEqual(first, second)
        with tarfile.open(fileobj=io.BytesIO(first), mode="r:gz") as archive:
            members = archive.getmembers()
            self.assertEqual([member.name for member in members], ["backend/routes/search.py", "build/страница.html"])
            self.assertTrue(all(member.isfile() for member in members))
            self.assertEqual({member.name: archive.extractfile(member).read() for member in members}, contents)

    def test_unicode_file_identity_matches_server_and_literal_utf8_encoding(self):
        files = {"build/ёж.txt": "b" * 64, "index.html": "a" * 64}
        encoded = ('{"build/ёж.txt":"' + "b" * 64 + '","index.html":"' + "a" * 64 + '"}').encode("utf-8")
        expected = hashlib.sha256(encoded).hexdigest()
        self.assertEqual(publish.canonical(files), expected)
        self.assertEqual(switch.canonical(files), expected)


class SafeReleasePathTests(unittest.TestCase):
    def test_relative_application_path_is_accepted(self):
        self.assertEqual(switch.safe_path("static/js/main.js"), PurePosixPath("static/js/main.js"))

    def test_unsafe_release_paths_are_rejected(self):
        for name in ("", ".", "..", "../server.py", "backend/../server.py", "/server.py", "C:/server.py", "backend\\server.py", "server.py\x00"):
            with self.subTest(path=name):
                with self.assertRaises(switch.ValidationError):
                    switch.safe_path(name)


class ReleaseMetadataTests(unittest.TestCase):
    def setUp(self):
        before = {"backend/server.py": "1" * 64, "backend/routes/search.py": "2" * 64}
        after = {"backend/server.py": "1" * 64, "backend/routes/search.py": "3" * 64}
        self.meta = {
            "schema": 1,
            "base": BACKUP_GIT,
            "git": TARGET_GIT,
            "previous_release": "4" * 64,
            "previous_gateway": "5" * 64,
            "previous_analytics": "6" * 64,
            "release": "7" * 64,
            "package_sha": "8" * 64,
            "package_bytes": 1024,
            "gateway_config_sha": "6" * 64,
            "baseline_backend_files": before,
            "backend_files": after,
            "backend_changes": {"backend/routes/search.py": {"before": "2" * 64, "after": "3" * 64}},
        }

    def test_route_update_accepts_complete_baseline_with_unchanged_startup(self):
        self.assertEqual(switch.validate_metadata(self.meta), self.meta)
        second = copy.deepcopy(self.meta)
        second["schema"] = 2
        self.assertEqual(switch.validate_metadata(second), second)

    def test_omitted_or_forged_diff_cannot_hide_runtime_changes(self):
        for changes in ({}, {"backend/routes/search.py": {"before": "2" * 64, "after": "9" * 64}}):
            with self.subTest(changes=changes):
                value = copy.deepcopy(self.meta)
                value["backend_changes"] = changes
                with self.assertRaises(switch.ValidationError):
                    switch.validate_metadata(value)

    def test_unsafe_startup_data_and_dependency_changes_need_manual_release(self):
        for path in ("backend/server.py", "backend/data/import.json", "backend/scripts/import.py", "backend/requirements.txt", "backend/config/settings.py", "backend/utils/database.py"):
            with self.subTest(path=path):
                value = copy.deepcopy(self.meta)
                value["baseline_backend_files"][path] = "1" * 64
                value["backend_files"][path] = "a" * 64
                value["backend_changes"][path] = {"before": "1" * 64, "after": "a" * 64}
                with self.assertRaises(switch.ValidationError):
                    switch.validate_metadata(value)

    def test_editorial_config_cannot_change_during_unattended_code_release(self):
        value = copy.deepcopy(self.meta)
        value["gateway_config_sha"] = "9" * 64
        with self.assertRaises(switch.ValidationError):
            switch.validate_metadata(value)

    def test_invalid_or_missing_complete_baseline_is_rejected(self):
        for before in (None, {}, {"backend/tests/test_x.py": "1" * 64}, {"backend/server.py": "not-a-hash"}):
            with self.subTest(baseline=before):
                value = copy.deepcopy(self.meta)
                value["baseline_backend_files"] = before
                with self.assertRaises(switch.ValidationError):
                    switch.validate_metadata(value)

    def test_unknown_and_missing_metadata_schema_fail_closed(self):
        for schema in (None, 0, 3, "1"):
            with self.subTest(schema=schema):
                value = copy.deepcopy(self.meta)
                if schema is None:
                    value.pop("schema")
                else:
                    value["schema"] = schema
                with self.assertRaises(switch.ValidationError):
                    switch.validate_metadata(value)

    def stage_checkpoint_metadata(self):
        value = copy.deepcopy(self.meta)
        value.update(base="9306643b271e44843f5e06d607769f51ad4f8f4c", git="c09daa3aafba9c8349a9425b6231d860a434687e")
        value["backend_files"]["backend/server.py"] = "a" * 64
        value["backend_changes"]["backend/server.py"] = {"before": "1" * 64, "after": "a" * 64}
        return value

    def test_stage_checkpoint_exception_requires_explicit_mode_and_exact_git_pair(self):
        value = self.stage_checkpoint_metadata()
        with self.assertRaises(switch.ValidationError):
            switch.validate_metadata(value)
        self.assertEqual(switch.validate_metadata(value, stage_rehearsal=True), value)
        for field in ("base", "git"):
            with self.subTest(wrong=field):
                altered = copy.deepcopy(value)
                altered[field] = "f" * 40
                with self.assertRaises(switch.ValidationError):
                    switch.validate_metadata(altered, stage_rehearsal=True)

    def test_stage_checkpoint_exception_never_allows_dependency_change(self):
        value = self.stage_checkpoint_metadata()
        value["backend_files"]["backend/requirements.txt"] = "a" * 64
        value["backend_changes"]["backend/requirements.txt"] = {"before": None, "after": "a" * 64}
        with self.assertRaises(switch.ValidationError):
            switch.validate_metadata(value, stage_rehearsal=True)

    def test_stage_checkpoint_ids_and_origin_do_not_enable_exception_on_other_site(self):
        with tempfile.TemporaryDirectory(prefix="humorpedia-stage-anchor-tests-") as temp:
            site, work = Path(temp) / "site", Path(temp) / "work"
            site.mkdir()
            (site / "compose.yml").write_bytes(b"# fixture\n")
            with self.assertRaises(switch.ValidationError):
                switch.Switch(self.stage_checkpoint_metadata(), site, work, "https://77.105.139.231", base_git="9306643b271e44843f5e06d607769f51ad4f8f4c")


class BuildIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="humorpedia-release-tests-")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        content = b"<!doctype html><title>Public fixture</title>"
        (self.folder / "index.html").write_bytes(content)
        self.files = {"index.html": hashlib.sha256(content).hexdigest()}
        encoded = json.dumps(self.files, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.revision = hashlib.sha256(encoded).hexdigest()
        self.manifest = {"schema_version": 1, "release_id": self.revision, "files": self.files}
        self.save_manifest()

    def save_manifest(self):
        (self.folder / "public-html-release.json").write_text(json.dumps(self.manifest), encoding="utf-8")

    def test_intact_build_accepts_independently_computed_revision(self):
        result = switch.validate_build(self.folder, self.revision)
        self.assertEqual(result["release_id"], self.revision)
        self.assertEqual(result["files"], self.files)

    def test_changed_missing_or_extra_payload_is_rejected(self):
        mutations = {
            "changed": lambda: (self.folder / "index.html").write_bytes(b"tampered"),
            "missing": lambda: (self.folder / "index.html").unlink(),
            "extra": lambda: (self.folder / "unexpected.js").write_bytes(b"unlisted"),
        }
        for label, mutate in mutations.items():
            with self.subTest(label=label):
                original = (self.folder / "index.html").read_bytes()
                mutate()
                try:
                    with self.assertRaises(switch.ValidationError):
                        switch.validate_build(self.folder, self.revision)
                finally:
                    (self.folder / "index.html").write_bytes(original)
                    (self.folder / "unexpected.js").unlink(missing_ok=True)

    def test_other_revision_cannot_be_activated(self):
        with self.assertRaises(switch.ValidationError):
            switch.validate_build(self.folder, "a" * 64)

    def test_forged_manifest_revision_is_rejected(self):
        self.manifest["release_id"] = "a" * 64
        self.save_manifest()
        with self.assertRaises(switch.ValidationError):
            switch.validate_build(self.folder)

    def test_unknown_manifest_schema_fails_closed(self):
        self.manifest["schema_version"] = 2
        self.save_manifest()
        with self.assertRaises(switch.ValidationError):
            switch.validate_build(self.folder)

    def test_manifest_cannot_escape_release_directory(self):
        self.manifest["files"] = {"../outside.txt": "a" * 64}
        encoded = json.dumps(self.manifest["files"], sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.manifest["release_id"] = hashlib.sha256(encoded).hexdigest()
        self.save_manifest()
        with self.assertRaises(switch.ValidationError):
            switch.validate_build(self.folder)

    def test_payload_symlink_cannot_leave_release_directory(self):
        with tempfile.TemporaryDirectory(prefix="humorpedia-outside-tests-") as outside:
            target = Path(outside) / "outside.html"
            target.write_bytes((self.folder / "index.html").read_bytes())
            (self.folder / "index.html").unlink()
            try:
                (self.folder / "index.html").symlink_to(target)
            except OSError as exc:
                self.skipTest(f"Creating symlinks is unavailable: {exc.__class__.__name__}")
            with self.assertRaises(switch.ValidationError):
                switch.validate_build(self.folder, self.revision)


class BoundFileWriteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="humorpedia-bound-tests-")
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def test_bound_file_keeps_inode_and_updates_content(self):
        target = self.folder / "config.js"
        target.write_bytes(b"old public config")
        before = target.stat().st_ino
        switch.put_bound(target, b"new public config")
        self.assertEqual(target.read_bytes(), b"new public config")
        self.assertEqual(target.stat().st_ino, before)

    def test_hardlinked_bound_file_rejected_without_changing_snapshot(self):
        target = self.folder / "config.js"
        snapshot = self.folder / "snapshot.js"
        target.write_bytes(b"old public config")
        try:
            os.link(target, snapshot)
        except PermissionError:
            self.skipTest("Creating hardlinks is unavailable in this environment")
        with self.assertRaises(switch.ValidationError):
            switch.put_bound(target, b"new public config")
        self.assertEqual(target.read_bytes(), b"old public config")
        self.assertEqual(snapshot.read_bytes(), b"old public config")

    def test_directory_cannot_be_overwritten_as_bound_file(self):
        target = self.folder / "config.js"
        target.mkdir()
        with self.assertRaises(switch.ValidationError):
            switch.put_bound(target, b"new public config")
        self.assertTrue(target.is_dir())

    def test_symlink_cannot_redirect_bound_file_write(self):
        target = self.folder / "config.js"
        outside = self.folder / "outside.js"
        outside.write_bytes(b"keep this config")
        try:
            target.symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"Creating symlinks is unavailable: {exc.__class__.__name__}")
        with self.assertRaises(switch.ValidationError):
            switch.put_bound(target, b"new public config")
        self.assertEqual(outside.read_bytes(), b"keep this config")


def write_fixture_build(folder, candidate=False):
    folder.mkdir(parents=True, exist_ok=True)
    asset = "index-new.js" if candidate else "index-old.js"
    contents = {
        "index.html": (f'<html><div id="html-pilot-fallback"><div id="root"></div></div><script src="/assets/{asset}"></script></html>').encode(),
        "assets/index-old.js": b"console.log('old fixture');",
    }
    if candidate:
        contents["assets/index-new.js"] = b"console.log('new fixture');"
    for name, data in contents.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    files = {name: hashlib.sha256(data).hexdigest() for name, data in contents.items()}
    encoded = json.dumps(files, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    revision = hashlib.sha256(encoded).hexdigest()
    (folder / "public-html-release.json").write_text(json.dumps({"schema_version": 1, "release_id": revision, "files": files}), encoding="utf-8")
    return revision


class FixtureSwitch(switch.Switch):
    """Keep file switching real; replace only external Docker/HTTP processes."""

    def __init__(self, meta, site, work_dir):
        super().__init__(meta, site, work_dir, "https://fixture.invalid")
        self.active_revision = meta["previous_release"]
        self.fail_candidate_health_once = False
        self.process_commands = []
        self.canary_running = False
        self.worker_generation = 0

    def run(self, *cmd, timeout=35):
        args = [str(item) for item in cmd]
        self.process_commands.append(args)
        if args[0] == "curl":
            url = args[-1]
            self.assert_fixture_origin(url)
            name = url.removeprefix(self.public_url).lstrip("/")
            if name == "config.js":
                return self.overlay.read_bytes()
            if name == "api/ready":
                return b'{"status":"ready"}'
            if name.startswith("assets/"):
                return (self.build / name).read_bytes()
            if name in ("", "kvn/vl-kvn/vl-2009", "kvn/vl-kvn/vl-2010"):
                return (self.build / "index.html").read_bytes()
            raise AssertionError("Unexpected fixture public request")
        if args[:3] == ["docker", "inspect", "--format"]:
            if len(args) != 5 or ".Config.Env" in args[3]:
                raise AssertionError("Unsafe/unknown inspection request")
            bind = lambda source, target: {"Type": "bind", "Source": str(source), "Destination": target, "RW": False}
            if args[-1] == "a" * 12:
                return json.dumps({"image": "fixture-backend", "image_id": "sha256:" + "1" * 64, "working_dir": "/release/backend", "command": ["gunicorn", "server:app", "--workers", "1"], "mounts": [bind(self.code / "backend", "/release/backend"), bind(self.build, "/opt/public-html/build")]}).encode()
            if args[-1] == "b" * 12:
                return json.dumps({"image": "fixture-frontend", "image_id": "sha256:" + "2" * 64, "working_dir": "/", "command": ["nginx"], "mounts": [bind(self.site / "web-build", "/usr/share/nginx/html"), bind(self.overlay, "/usr/share/nginx/html/config.js"), bind(self.gateway, "/etc/nginx/conf.d/default.conf")]}).encode()
            raise AssertionError("Unknown inspected fixture container")
        if args[:6] != ["docker", "compose", "--project-directory", str(self.site), "-f", str(self.compose)]:
            raise AssertionError("Unexpected external command")
        tail = args[6:]
        if tail == ["ps", "--format", "{{.Service}}"]:
            return b"backend\nfrontend\nmongodb\n"
        if tail == ["ps", "-q", "backend"]:
            return b"a" * 12
        if tail == ["ps", "-q", "frontend"]:
            return b"b" * 12
        if tail == ["ps", "--format", "{{.Service}} {{.Health}}"]:
            if self.fail_candidate_health_once and self.active_revision == self.meta["release"]:
                self.fail_candidate_health_once = False
                return b"backend unhealthy\nfrontend healthy\nmongodb healthy\n"
            return b"backend healthy\nfrontend healthy\nmongodb healthy\n"
        if tail == ["exec", "-T", "frontend", "sha256sum", "/usr/share/nginx/html/config.js"]:
            return (hashlib.sha256(self.overlay.read_bytes()).hexdigest() + "  /usr/share/nginx/html/config.js\n").encode()
        if tail in (["exec", "-T", "frontend", "nginx", "-t"], ["exec", "-T", "frontend", "nginx", "-s", "reload"]):
            return b""
        if tail[:4] == ["exec", "-d", "-T", "backend"]:
            if tail[4:6] != ["python", "-c"] or "os.execv" not in tail[-1] or "'--lifespan','off'" not in tail[-1]:
                raise AssertionError("Unexpected canary launch")
            self.canary_running = True
            return b""
        if tail[:3] != ["exec", "-T", "backend"]:
            raise AssertionError("Unexpected Docker operation")
        app = tail[3:]
        if app == ["sh", "-c", "kill -HUP 1"]:
            self.active_revision = json.loads((self.build / "public-html-release.json").read_bytes())["release_id"]
            self.worker_generation += 1
            return b""
        if app[:2] == ["python", "-c"] and all(field in app[-1] for field in ("previous_alive", '"master"', '"workers"')):
            return json.dumps({"master": {"pid": 1, "start": "10", "state": "S"},
                               "workers": [{"pid": 100 + self.worker_generation, "start": str(1000 + self.worker_generation), "state": "S"}],
                               "previous_alive": []}).encode()
        if app[:2] == ["python", "-c"] and "Canary PID exists" in app[-1]:
            return b""
        if app[:2] == ["python", "-c"] and "signal.SIGTERM" in app[-1]:
            self.canary_running = False
            return b""
        if app[0] != "curl":
            raise AssertionError("Unexpected backend process")
        url = app[-1]
        if not url.startswith(("http://127.0.0.1:8001/", "http://127.0.0.1:18002/")):
            raise AssertionError("Unexpected backend destination")
        revision = self.meta["release"] if ":18002/" in url else self.active_revision
        if url.endswith("/_internal/public-html/state"):
            return ("HTTP/1.1 200 OK\r\nX-Humorpedia-Release: " + revision + '\r\n\r\n{"status":"ready","indexing_enabled":false}').encode()
        if url.endswith("/_internal/public-html/dispatch"):
            return b'<html><div id="html-pilot-fallback"><div id="root"></div></div></html>'
        if url.endswith("/api/content/kvn/vl-kvn/seasons-nav"):
            return b'{"items":[{"year":2009}]}'
        raise AssertionError("Unexpected backend request")

    def assert_fixture_origin(self, url):
        if not url.startswith(self.public_url + "/"):
            raise AssertionError("Fixture must not contact a real origin")


class ApplicationLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="humorpedia-lifecycle-tests-")
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.site, self.work = root / "site", root / "release-work"
        self.site.mkdir()
        self.work.mkdir()
        old_revision = write_fixture_build(self.site / "build")
        shutil.copytree(self.site / "build", self.site / "web-build")
        backend = self.site / "code/backend"
        (backend / "routes").mkdir(parents=True)
        (backend / "server.py").write_bytes(b"# unchanged fixture startup\n")
        (backend / "routes/search.py").write_bytes(b"# old fixture route\n")
        overlay = self.site / "gateway/config.js"
        overlay.parent.mkdir(parents=True)
        overlay.write_bytes(b"window.PUBLIC_ANALYTICS='keep fixture';\n")
        blocks = ["location ~ ^/(people|articles)/[^/]+/?$", "location = /robots.txt", "location = /sitemap.xml", "location /", "location ~* ^/(api|media|images|uploads)(/|$)"]
        gateway = self.site / "gateway/stage-gateway.conf"
        gateway.write_text('server {\n    add_header X-Humorpedia-Release "' + old_revision + '";\n' + "".join("    " + location + " {\n        proxy_pass http://backend:8001;\n    }\n" for location in blocks) + "}\n", encoding="utf-8")
        (self.site / "ops").mkdir()
        (self.site / "ops/compose.yml").write_bytes(b"# public fixture compose metadata\n")
        (self.site / "ops/release.json").write_text(json.dumps({"git": BACKUP_GIT, "frontend_release": old_revision, "preserved": "fixture"}), encoding="utf-8")
        (self.site / "ops/domain-edge-state.json").write_text(json.dumps({"hashes": {"gateway": hashlib.sha256(gateway.read_bytes()).hexdigest()}}), encoding="utf-8")
        for name in ("media/editorial.txt", "uploads/user.txt", ".env"):
            path = self.site / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"private-dummy-fixture-unchanged")
        candidate = root / "package"
        new_revision = write_fixture_build(candidate / "build", candidate=True)
        shutil.copytree(backend, candidate / "backend")
        (candidate / "backend/routes/search.py").write_bytes(b"# new fixture route\n")
        before = {path.relative_to(self.site / "code").as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in backend.rglob("*") if path.is_file()}
        after = {path.relative_to(candidate).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest() for path in (candidate / "backend").rglob("*") if path.is_file()}
        archive = self.work / "release.tar.gz"
        with tarfile.open(archive, "w:gz") as stream:
            for path in candidate.rglob("*"):
                if path.is_file():
                    stream.add(path, arcname=path.relative_to(candidate).as_posix(), recursive=False)
        meta = {"schema": 1, "base": BACKUP_GIT, "git": TARGET_GIT, "previous_release": old_revision,
                "previous_gateway": hashlib.sha256(gateway.read_bytes()).hexdigest(), "previous_analytics": hashlib.sha256(overlay.read_bytes()).hexdigest(),
                "release": new_revision, "package_sha": hashlib.sha256(archive.read_bytes()).hexdigest(), "package_bytes": archive.stat().st_size,
                "baseline_backend_files": before, "backend_files": after,
                "backend_changes": {"backend/routes/search.py": {"before": before["backend/routes/search.py"], "after": after["backend/routes/search.py"]}}}
        self.engine = FixtureSwitch(meta, self.site, self.work)
        self.before = self.live_files()
        self.overlay_inode = overlay.stat().st_ino

    def live_files(self):
        return {p.relative_to(self.site).as_posix(): p.read_bytes() for p in self.site.rglob("*") if p.is_file() and not any(part.startswith(".daily-canary-") for part in p.parts)}

    def add_package_member(self, member, data=b""):
        archive = self.work / "release.tar.gz"
        with tarfile.open(archive, "r:gz") as stream:
            existing = [(item, stream.extractfile(item).read()) for item in stream.getmembers()]
        with tarfile.open(archive, "w:gz") as stream:
            for item, content in existing:
                stream.addfile(item, io.BytesIO(content))
            stream.addfile(member, io.BytesIO(data) if member.isfile() else None)
        self.engine.meta["package_sha"] = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.engine.meta["package_bytes"] = archive.stat().st_size

    def test_prepare_checks_and_snapshots_without_replacing_live_application(self):
        result = self.engine.prepare()
        self.assertTrue(result["prepared"])
        self.assertEqual(self.live_files(), self.before)
        self.assertEqual((self.engine.stage / "backend/routes/search.py").read_bytes(), b"# new fixture route\n")

    def test_activate_state_and_rollback_preserve_live_data_and_public_config(self):
        self.engine.prepare()
        receipt = self.engine.activate()
        self.assertEqual(receipt["git"], TARGET_GIT)
        self.assertFalse(self.engine.canary.exists())
        self.assertFalse(self.engine.canary_running)
        self.assertTrue((self.engine.stage / "backend/routes/search.py").is_file())
        self.assertEqual(self.engine.state()["git"], TARGET_GIT)
        self.assertEqual((self.site / "code/backend/routes/search.py").read_bytes(), b"# new fixture route\n")
        for name in ("media/editorial.txt", "uploads/user.txt", ".env", "gateway/config.js"):
            self.assertEqual((self.site / name).read_bytes(), self.before[name])
        self.assertEqual((self.site / "gateway/config.js").stat().st_ino, self.overlay_inode)
        rollback = self.engine.rollback()
        self.assertEqual(rollback["restored_git"], BACKUP_GIT)
        self.assertEqual(self.live_files(), self.before)

    def test_failed_health_check_restores_application_before_raising(self):
        self.engine.prepare()
        self.engine.fail_candidate_health_once = True
        with self.assertRaises(switch.ValidationError):
            self.engine.activate()
        self.assertEqual(self.live_files(), self.before)
        self.assertTrue((self.engine.folder / "rollback.json").is_file())
        self.assertFalse((self.engine.folder / "receipt.json").exists())
        self.assertFalse(self.engine.canary.exists())
        self.assertFalse(self.engine.canary_running)

    def test_failed_rollback_retains_canary_and_recovery_evidence(self):
        self.engine.prepare()
        self.engine.fail_candidate_health_once = True
        with mock.patch.object(self.engine, "restore", side_effect=switch.ValidationError("injected rollback failure")):
            with self.assertRaises(switch.ValidationError):
                self.engine.activate()
        recovery = json.loads((self.engine.folder / "recovery-needed.json").read_bytes())
        self.assertTrue(recovery["recovery_needed"])
        self.assertTrue(recovery["canary_retained"])
        self.assertEqual(recovery["canary_source"], str(self.engine.canary))
        self.assertEqual(recovery["canary_pidfile"], self.engine.pidfile)
        self.assertEqual(recovery["canary_port"], 18002)
        self.assertEqual(recovery["candidate_release"], self.engine.meta["release"])
        self.assertTrue(self.engine.canary.is_dir())
        self.assertTrue(self.engine.canary_running)
        self.assertFalse((self.engine.folder / "receipt.json").exists())
        self.assertEqual(json.loads((self.engine.folder / "rollback-failed.json").read_bytes()), recovery)
        self.assertFalse(any("signal.SIGTERM" in command[-1] for command in self.engine.process_commands))

    def test_unrelated_runtime_drift_blocks_activation_before_any_replacement(self):
        self.engine.prepare()
        other = self.site / "code/backend/server.py"
        other.write_bytes(b"# independently changed startup\n")
        drifted = self.live_files()
        with self.assertRaises(switch.ValidationError):
            self.engine.activate()
        self.assertEqual(self.live_files(), drifted)
        self.assertFalse((self.engine.folder / "activation-started.json").exists())

    def test_editorial_config_change_blocks_rollback_without_replacing_any_file(self):
        self.engine.prepare()
        self.engine.activate()
        (self.site / "gateway/config.js").write_bytes(b"window.PUBLIC_ANALYTICS='new editor value';\n")
        edited = self.live_files()
        with self.assertRaises(switch.ValidationError):
            self.engine.rollback()
        self.assertEqual(self.live_files(), edited)

    def test_other_active_release_blocks_rollback_without_replacing_any_file(self):
        self.engine.prepare()
        self.engine.activate()
        marker = self.site / "ops/release.json"
        record = json.loads(marker.read_bytes())
        record["git"] = "d" * 40
        marker.write_text(json.dumps(record), encoding="utf-8")
        different_release = self.live_files()
        with self.assertRaises(switch.ValidationError):
            self.engine.rollback()
        self.assertEqual(self.live_files(), different_release)

    def test_package_traversal_is_rejected_without_touching_live_application(self):
        member = tarfile.TarInfo("../escaped.txt")
        member.size = 4
        self.add_package_member(member, b"evil")
        with self.assertRaises(switch.ValidationError):
            self.engine.prepare()
        self.assertEqual(self.live_files(), self.before)
        self.assertFalse((self.engine.folder / "escaped.txt").exists())

    def test_package_symlink_is_rejected_without_needing_os_symlink_privilege(self):
        member = tarfile.TarInfo("backend/external.py")
        member.type = tarfile.SYMTYPE
        member.linkname = "../../outside.py"
        self.add_package_member(member)
        with self.assertRaises(switch.ValidationError):
            self.engine.prepare()
        self.assertEqual(self.live_files(), self.before)
        self.assertFalse((self.engine.stage / "backend/external.py").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
