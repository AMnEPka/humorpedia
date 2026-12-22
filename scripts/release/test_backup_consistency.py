"""Offline invariants for view-tolerant but otherwise strict backup consistency."""
from contextlib import redirect_stdout
import gzip
import hashlib
import os
import io
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from bson import BSON, Binary, Code, DBRef, Decimal128, Int64, MaxKey, MinKey, ObjectId, Regex, Timestamp

import backup_consistency as consistency
import server_backup as backup

CORE = {}
exec(consistency.COMPARE_PROGRAM + consistency.BSON_PROGRAM, CORE)


def inventory(rows, namespace='humorpedia.people', options=None, indexes=None):
    accumulator = CORE['CollectionFingerprint'](namespace)
    for row in rows:
        accumulator.add(row if isinstance(row, bytes) else BSON.encode(row))
    return {namespace: accumulator.finish({'type': 'collection', 'options': options or {}},
        indexes if indexes is not None else [{'name': '_id_', 'key': {'_id': 1}}])}


class Consistency(unittest.TestCase):
    def test_views_are_ignored_only_for_nine_exact_namespaces(self):
        for name in ('people', 'teams', 'news', 'articles', 'kvn', 'shows', 'quizzes', 'cities', 'sections'):
            key = 'humorpedia.' + name
            before = inventory([{'_id': 1, 'views': 4, 'title': 'same'}], key)
            after = inventory([{'_id': 1, 'views': 5, 'title': 'same'}], key)
            self.assertEqual(consistency.compare_snapshots(before, after), [])
            self.assertEqual(consistency.fingerprint(before), consistency.fingerprint(after))
            self.assertNotEqual(before[key]['sha256'], after[key]['sha256'])
        for key in ('humorpedia.seasons', 'humorpedia.people2', 'admin.people', 'stage.people',
                    'humorpedia.cities2', 'humorpedia.sections2', 'admin.cities', 'admin.sections'):
            before = inventory([{'_id': 1, 'views': 4}], key)
            after = inventory([{'_id': 1, 'views': 5}], key)
            self.assertEqual(consistency.compare_snapshots(before, after)[0]['fields'], ['views'])

    def test_memoryview_raw_bson_is_accepted(self):
        acc = CORE['CollectionFingerprint']('humorpedia.people')
        raw = BSON.encode({'_id': 1, 'title': 'x', 'views': 3})
        acc.add(memoryview(raw))
        self.assertEqual(acc.finish({'type': 'collection'}, [])['sha256'], hashlib.sha256(raw).hexdigest())

    def test_non_counter_views_remain_protected(self):
        before = inventory([{'_id': 1, 'views': 1}])
        for value in ('secret', {'x': 1}, [1], None, -1, 1.5, True):
            after = inventory([{'_id': 1, 'views': value}])
            self.assertIn('views', consistency.compare_snapshots(before, after)[0]['fields'])

    def test_views_presence_is_ignored(self):
        before = inventory([{'_id': 1, 'title': 'x'}])
        after = inventory([{'_id': 1, 'title': 'x', 'views': 1}])
        self.assertEqual(consistency.compare_snapshots(before, after), [])

    def test_nested_views_and_unknown_fields_remain_protected(self):
        for field, value in [('data', {'views': 2}), ('future_field', ['new']), ('Views', 2)]:
            before = inventory([{'_id': 1, 'views': 1, field: None}])
            after = inventory([{'_id': 1, 'views': 2, field: value}])
            self.assertEqual(consistency.compare_snapshots(before, after)[0]['fields'], [field])

    def test_field_addition_and_removal(self):
        before = inventory([{'_id': 1}])
        after = inventory([{'_id': 1, 'unknown': None}])
        self.assertEqual(consistency.compare_snapshots(before, after)[0]['fields'], ['unknown'])
        self.assertEqual(consistency.compare_snapshots(after, before)[0]['fields'], ['unknown'])

    def test_document_insert_delete_and_replacement(self):
        before = inventory([{'_id': 1, 'title': 'x'}])
        after = inventory([{'_id': 1, 'title': 'x'}, {'_id': 2, 'title': 'x'}])
        for left, right in ((before, after), (after, before)):
            self.assertIn('$documents', consistency.compare_snapshots(left, right)[0]['fields'])
        replaced = inventory([{'_id': 2, 'title': 'x'}])
        self.assertIn('_id', consistency.compare_snapshots(before, replaced)[0]['fields'])

    def test_field_hashes_are_bound_to_document_identity(self):
        before = inventory([{'_id': 1}, {'_id': 2, 'title': 'same'}])
        after = inventory([{'_id': 1, 'title': 'same'}, {'_id': 2}])
        self.assertEqual(consistency.compare_snapshots(before, after)[0]['fields'], ['title'])

    def test_collection_creation_removal(self):
        state = inventory([])
        for left, right in (({}, state), (state, {})):
            self.assertEqual(consistency.compare_snapshots(left, right),
                             [{'collection': 'humorpedia.people', 'fields': ['$collection']}])

    def test_options_and_indexes_are_protected_even_with_view_change(self):
        before = inventory([{'_id': 1, 'views': 1}])
        for kwargs in ({'options': {'validator': {'x': {'$type': 'int'}}}},
                       {'indexes': [{'name': 'views_1', 'key': {'views': 1}}]}):
            after = inventory([{'_id': 1, 'views': 2}], **kwargs)
            self.assertEqual(consistency.compare_snapshots(before, after)[0]['fields'], ['$schema'])

    def test_numeric_bson_types_remain_distinct(self):
        variants = [7, Int64(7), 7.0, Decimal128('7')]
        for left, right in zip(variants, variants[1:]):
            self.assertEqual(consistency.compare_snapshots(
                inventory([{'_id': 1, 'number': left}]), inventory([{'_id': 1, 'number': right}])
            )[0]['fields'], ['number'])

    def test_bson_types_and_top_level_order_preserve_raw_bytes(self):
        row = {'_id': ObjectId(), 'double': 1.1, 'string': 'тест', 'doc': {'views': 2},
               'array': [1, 'a'], 'binary': Binary(b'\0\1\xff', 2), 'boolean': True,
               'null': None, 'regex': Regex('x', 'i'), 'ref': DBRef('x', 1),
               'code': Code('a()', {'a': 1}), 'timestamp': Timestamp(4, 5),
               'long': Int64(1), 'decimal': Decimal128('1.1'), 'max': MaxKey(), 'min': MinKey()}
        raw = BSON.encode(row)
        acc = CORE['CollectionFingerprint']('humorpedia.seasons')
        acc.add(raw)
        result = acc.finish({'type': 'collection'}, [])
        self.assertEqual(result['sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result['sha256'], result['consistency_sha256'])
        self.assertEqual(set(result['field_sha256']), set(row))
        reordered = {'_id': row['_id'], **dict(reversed(list(row.items())[1:]))}
        self.assertIn('$document', consistency.compare_snapshots(inventory([row]), inventory([reordered]))[0]['fields'])

    def test_deprecated_undefined_and_null_remain_distinct(self):
        # BSON undefined (0x06) would become null after a decode/re-encode roundtrip.
        undefined = struct.pack('<i', 8) + b'\x06x\x00\x00'
        null = struct.pack('<i', 8) + b'\x0ax\x00\x00'
        self.assertEqual(consistency.compare_snapshots(inventory([undefined]), inventory([null]))[0]['fields'], ['x'])

    def test_invalid_bson_fails_closed(self):
        for raw in (b'', b'\x05\0\0\0x', b'\x08\0\0\0\x20x\0\0'):
            with self.assertRaises(ValueError):
                list(CORE['bson_elements'](raw))

    def test_safe_diagnostic_has_names_only_and_escapes_controls(self):
        before = inventory([{'_id': 'private-identity', 'title': 'private-before'}])
        after = inventory([{'_id': 'private-identity', 'title': 'private-after', 'odd\nfield': 'secret'}])
        message = consistency.safe_change_summary(consistency.compare_snapshots(before, after))
        self.assertIn('humorpedia.people', message)
        self.assertIn('title', message)
        self.assertIn('odd\\nfield', message)
        for value in ('private-identity', 'private-before', 'private-after', 'secret', '\n'):
            self.assertNotIn(value, message)

    def test_diagnostic_is_bounded(self):
        changes = [{'collection': 'x'*1000, 'fields': ['y'*1000]*200}]*200
        self.assertLess(len(consistency.safe_change_summary(changes)), 72000)

    def test_metadata_grows_with_fields_not_documents(self):
        state = inventory([{'_id': n, 'title': str(n), 'views': n} for n in range(1000)])
        self.assertLess(len(json.dumps(state)), 650)
        self.assertNotIn('views', state['humorpedia.people']['field_sha256'])

    def test_remote_compare_program_matches_host(self):
        scope = {}
        exec(consistency.COMPARE_PROGRAM, scope)
        before, after = inventory([{'_id': 1}]), inventory([{'_id': 1, 'future': 2}])
        self.assertEqual(scope['compare_snapshots'](before, after), consistency.compare_snapshots(before, after))


class AsyncProgram(unittest.TestCase):
    def test_program_uses_awaited_metadata_cursors_and_raw_rows(self):
        class Cursor:
            def __init__(self, rows): self.rows = rows
            def __aiter__(self):
                async def iterate():
                    for row in self.rows: yield row
                return iterate()
            def sort(self, field, order):
                self_test.assertEqual((field, order), ('_id', 1))
                return self
        class Collection:
            def with_options(self, **kwargs): return self
            def find(self): return Cursor([SimpleNamespace(raw=BSON.encode({'_id': 1, 'views': 2}))])
            async def list_indexes(self): return Cursor([{'name': '_id_', 'key': {'_id': 1}}])
        class Database:
            name = 'stage'
            async def list_collections(self): return Cursor([{'name': 'people', 'type': 'collection'}])
            def __getitem__(self, name): return Collection()
        async def get_db(): return Database()
        self_test = self
        module = SimpleNamespace(get_db=get_db)
        with patch.dict('sys.modules', {'utils.database': module}), redirect_stdout(io.StringIO()) as output:
            exec(consistency.ASYNC_SNAPSHOT_PROGRAM,
                 {'DATABASE_NAME': 'stage', 'COLLECTION_NAMES': ('people',), 'REQUIRED_COLLECTIONS': {'people'}})
        self.assertEqual(json.loads(output.getvalue()), inventory([{'_id': 1, 'views': 2}], 'stage.people'))


class SyncProgram(unittest.TestCase):
    def test_all_existing_databases_collections_and_schema_are_covered(self):
        class Cursor(list):
            def sort(self, field, order):
                self_test.assertEqual((field, order), ('_id', 1))
                return self
        class Collection:
            def with_options(self, **kwargs): return self
            def find(self): return Cursor([SimpleNamespace(raw=memoryview(BSON.encode({'_id': 1, 'views': 2})))])
            def list_indexes(self): return [{'name': 'x_1', 'key': {'x': 1}}]
        class Database:
            def list_collections(self):
                return [{'name': 'future', 'type': 'collection', 'options': {'capped': False}}]
            def __getitem__(self, name): return Collection()
        class Client:
            def __init__(self, **kwargs): pass
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def list_database_names(self): return ['local', 'humorpedia', 'config', 'admin']
            def __getitem__(self, name): return Database()
        self_test = self
        with patch('pymongo.MongoClient', Client), redirect_stdout(io.StringIO()) as output:
            exec(consistency.SNAPSHOT_PROGRAM, {'OPTIONS': {'host': 'never-connect'}})
        result = json.loads(output.getvalue())
        self.assertEqual(set(result), {'humorpedia.future', 'admin.future'})
        for namespace in result:
            self.assertEqual({namespace: result[namespace]}, inventory([{'_id': 1, 'views': 2}], namespace,
                options={'capped': False}, indexes=[{'name': 'x_1', 'key': {'x': 1}}]))


class ArchiveIntegrity(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root/'db.gz'
        self.config = b'uri: mongodb://fake\npassword: fake-secret\n'
        self.payload = b'\x6d\xe2\x99\x81' + os.urandom(4096)
        self.path.write_bytes(gzip.compress(self.payload))

    def test_gzip_magic_and_dry_run_namespaces_remain_required(self):
        result = SimpleNamespace(returncode=0, stdout=b'humorpedia.news humorpedia.people humorpedia.teams', stderr=b'')
        with patch.object(backup.subprocess, 'run', return_value=result) as call:
            backup.verify_db_backup(self.root, self.path, config=self.config)
        args = call.call_args.args[0]
        self.assertIn('--dryRun', args[-1])
        self.assertIn(b'fake-secret', call.call_args.kwargs['input'])
        self.assertNotIn('fake-secret', repr(args))
        result.stdout = b'humorpedia.news humorpedia.people'
        with patch.object(backup.subprocess, 'run', return_value=result), self.assertRaisesRegex(ValueError, 'Cannot parse'):
            backup.verify_db_backup(self.root, self.path, config=self.config)

    def test_corrupt_gzip_and_wrong_magic_fail_before_dry_run(self):
        with patch.object(backup.subprocess, 'run') as call:
            self.path.write_bytes(gzip.compress(b'wrong magic' + os.urandom(4096)))
            with self.assertRaisesRegex(ValueError, 'magic'):
                backup.verify_db_backup(self.root, self.path, config=self.config)
            bad = bytearray(gzip.compress(self.payload))
            bad[-8] ^= 1
            self.path.write_bytes(bad)
            with self.assertRaises(gzip.BadGzipFile):
                backup.verify_db_backup(self.root, self.path, config=self.config)
            call.assert_not_called()

    def test_dump_remains_unfiltered_and_config_stays_off_command_line(self):
        (self.root/'.env').write_text('MONGO_INITDB_ROOT_USERNAME=root\nMONGO_INITDB_ROOT_PASSWORD=fake-secret\n')
        target = self.root/'full.gz'
        def run(args, **kwargs): kwargs['stdout'].write(b'full raw archive')
        with patch.object(backup.subprocess, 'run', side_effect=run) as call:
            config = backup.db_backup(self.root, target, validate=False)
        args = call.call_args.args[0]
        self.assertIn('mongodump', args)
        self.assertIn('--archive', args)
        self.assertFalse(any(x.startswith(('--db', '--collection', '--exclude')) for x in args))
        self.assertNotIn('fake-secret', repr(args))
        self.assertIn(b'fake-secret', config)
        self.assertEqual(target.read_bytes(), b'full raw archive')


class ServerCapture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.site = self.base/'site'
        self.work = self.base/'work'
        self.site.mkdir()
        self.work.mkdir()
        (self.site/'media/uploads').mkdir(parents=True)
        (self.site/'ops').mkdir()
        (self.site/'ops/release.json').write_text(json.dumps({'git': 'a'*40}))
        (self.site/'.env').write_text('private=value')
        (self.site/'media/uploads/photo').write_bytes(b'original')
        self.mock(backup, 'PRODUCTION', self.site)
        self.mock(backup, 'private_directory')
        self.mock(backup.subprocess, 'check_output', return_value=b'1 total\n')
        self.mock(backup.shutil, 'disk_usage', return_value=SimpleNamespace(free=10**12))
        self.mock(backup, 'write_new', side_effect=lambda path, data: path.write_bytes(data))
        self.verification = self.mock(backup, 'verify', return_value={'verified': True})
        self.mock(backup, 'rotate')
        self.mock(backup.os, 'fsync')  # The server is Linux; Windows rejects fsync on read-only handles.
        self.sleep = self.mock(backup.time, 'sleep')
        self.validate = self.mock(backup, 'verify_db_backup')
        self.dumps = []
        def dump(site, path, **kwargs):
            self.dumps.append(path)
            self.assertFalse(path.exists())
            path.write_bytes(b'complete dump')
        self.dump = self.mock(backup, 'db_backup', side_effect=dump)

    def mock(self, obj, name, *args, **kwargs):
        item = patch.object(obj, name, *args, **kwargs)
        self.addCleanup(item.stop)
        return item.start()

    def test_stable_capture_retains_formats_and_raw_archive(self):
        old = inventory([{'_id': 1, 'views': 1}])
        views = inventory([{'_id': 1, 'views': 2}])
        self.mock(backup, 'editorial_snapshot', side_effect=[old, views, views])
        self.assertEqual(backup.capture(self.site, self.work), {'verified': True})
        self.assertEqual(self.dump.call_count, 1)
        self.validate.assert_called_once()
        folder = self.verification.call_args.args[0]
        # Temporary directory was renamed; inspect the only verified daily directory.
        folder = next((self.work/backup.ROOT_NAME).iterdir())
        manifest = json.loads((folder/'manifest.json').read_bytes())
        self.assertEqual(manifest['schema'], 'vps-recovery-1')
        self.assertEqual(set(manifest['files']), set(backup.FILES))
        self.assertEqual((folder/'mongodb.archive.gz').read_bytes(), b'complete dump')
        self.assertEqual(manifest['editorial_sha256'], consistency.fingerprint(old))
        self.sleep.assert_not_called()

    def test_retry_recreates_every_artifact_after_immediate_change(self):
        old = inventory([{'_id': 1, 'title': 'old'}])
        new = inventory([{'_id': 1, 'title': 'new'}])
        self.mock(backup, 'editorial_snapshot', side_effect=[old, new, new, new, new])
        with redirect_stdout(io.StringIO()), patch('sys.stderr', io.StringIO()) as errors:
            backup.capture(self.site, self.work)
        self.assertEqual(self.dump.call_count, 2)
        self.assertNotEqual(self.dumps[0].parent, self.dumps[1].parent)
        self.assertFalse(self.dumps[0].parent.exists())
        self.assertEqual(self.validate.call_count, 1)
        self.sleep.assert_called_once_with(backup.RETRY_DELAY)
        self.assertIn('title', errors.getvalue())
        self.assertNotIn('"old"', errors.getvalue())

    def test_late_database_change_retries_full_attempt(self):
        old = inventory([{'_id': 1, 'x': 1}])
        new = inventory([{'_id': 1, 'x': 2}])
        self.mock(backup, 'editorial_snapshot', side_effect=[old, old, new, new, new, new])
        with patch('sys.stderr', io.StringIO()): backup.capture(self.site, self.work)
        self.assertEqual(self.dump.call_count, 2)
        self.assertEqual(self.validate.call_count, 2)

    def test_continuous_changes_stop_after_three_attempts_without_receipt(self):
        old, new = inventory([{'_id': 1}]), inventory([{'_id': 1, 'x': 2}])
        self.mock(backup, 'editorial_snapshot', side_effect=[old, new]*3)
        with patch('sys.stderr', io.StringIO()), self.assertRaises(backup.UnstableCapture):
            backup.capture(self.site, self.work)
        self.assertEqual(self.dump.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)
        self.assertEqual(list((self.work/backup.ROOT_NAME).iterdir()), [])
        self.verification.assert_not_called()

    def test_fatal_dump_error_does_not_retry_or_create_receipt(self):
        self.mock(backup, 'editorial_snapshot', return_value=inventory([]))
        self.dump.side_effect = RuntimeError('archive failure')
        with self.assertRaisesRegex(RuntimeError, 'archive failure'):
            backup.capture(self.site, self.work)
        self.assertEqual(self.dump.call_count, 1)
        self.sleep.assert_not_called()
        self.verification.assert_not_called()

    def test_deadline_stops_before_dump(self):
        self.mock(backup, 'CAPTURE_TIMEOUT', 0)
        with self.assertRaises(TimeoutError): backup.capture(self.site, self.work)
        self.dump.assert_not_called()
        self.verification.assert_not_called()

    def test_file_addition_removal_and_content_changes_are_detected(self):
        baseline = backup.file_inventory(self.site)
        path = self.site/'media/uploads/new'
        path.write_bytes(b'new')
        with self.assertRaises(backup.UnstableCapture):
            backup.files_backup(self.site, self.base/'added.tar', baseline=baseline)
        baseline = backup.file_inventory(self.site)
        path.unlink()
        with self.assertRaises(backup.UnstableCapture):
            backup.files_backup(self.site, self.base/'removed.tar', baseline=baseline)
        baseline = backup.file_inventory(self.site)
        (self.site/'media/uploads/photo').write_bytes(b'changed')
        with self.assertRaises(backup.UnstableCapture):
            backup.files_backup(self.site, self.base/'changed.tar', baseline=baseline)

    def test_files_remain_checked_after_dump_and_after_last_database_slice(self):
        old = inventory([{'_id': 1}])
        calls = 0
        def snapshot(*args):
            nonlocal calls
            calls += 1
            if calls == 3:
                (self.site/'media/uploads/photo').write_bytes(b'new version')
            return old
        self.mock(backup, 'editorial_snapshot', side_effect=snapshot)
        with patch('sys.stderr', io.StringIO()): backup.capture(self.site, self.work)
        self.assertEqual(self.dump.call_count, 2)

    def test_existing_verified_point_is_reused_without_recapture(self):
        self.mock(backup, 'editorial_snapshot', return_value=inventory([]))
        backup.capture(self.site, self.work)
        self.dump.reset_mock()
        backup.capture(self.site, self.work)
        self.dump.assert_not_called()

    def test_remaining_timeout_is_capped_by_total_budget(self):
        with patch.object(backup.time, 'monotonic', return_value=100):
            self.assertEqual(backup.remaining(110, 900), 10)
            with self.assertRaises(TimeoutError): backup.remaining(99, 900)


if __name__ == '__main__':
    unittest.main()
