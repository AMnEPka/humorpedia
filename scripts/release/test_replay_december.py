"""Release replay must fail closed even when an old repair exits successfully."""
import json
import tempfile
import unittest
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from unittest.mock import patch

from replay_december import STEPS, assess, command, execution_guard, run


class ReplayDecemberTests(unittest.TestCase):
    def test_successful_process_with_unresolved_report_is_rejected(self):
        step = next(s for s in STEPS if s['id'] == 'remaining-protocols')
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / 'preview.json'
            report.write_text(json.dumps({'unresolved': [{'reason': 'source changed'}],
                                         'summary': {'unresolved': 1}}))
            with self.assertRaisesRegex(ValueError, 'unresolved'):
                assess(step, '', report, verify=False)

    def test_repeat_requires_zero_derived_writes(self):
        step = next(s for s in STEPS if s['id'] == 'remaining-protocols')
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / 'verify.json'
            report.write_text(json.dumps({'unresolved': [], 'summary': {
                'source_documents': 0, 'source_fields': 0, 'derived_upserts': 1,
                'derived_removals': 0, 'unresolved': 0}}))
            with self.assertRaisesRegex(ValueError, 'derived_upserts'):
                assess(step, '', report, verify=True)

    def test_execution_needs_explicit_rehearsal_and_exact_database(self):
        for environment in ({}, {'HUMORPEDIA_RELEASE_REHEARSAL': '1', 'DB_NAME': 'humorpedia'}):
            with self.assertRaises(ValueError):
                execution_guard(environment)
        execution_guard({'HUMORPEDIA_RELEASE_REHEARSAL': '1', 'DB_NAME': 'humorpedia_unified',
                         'MONGO_URL': 'mongodb://labmongo:27017/?authSource=admin'})

    def test_same_database_name_and_flag_never_authorize_primary_mongo(self):
        base = {'HUMORPEDIA_RELEASE_REHEARSAL': '1', 'DB_NAME': 'humorpedia_unified'}
        for uri in (None, 'mongodb://mongo:27017', 'mongodb://localhost:27017',
                    'mongodb://labmongo@mongo:27017', 'mongodb://labmongo,mongo:27017',
                    'mongodb+srv://labmongo'):
            environment = dict(base)
            if uri:
                environment['MONGO_URL'] = uri
            with self.subTest(uri=uri), self.assertRaisesRegex(ValueError, 'MONGO_URL'):
                execution_guard(environment)

    def test_packages_resolve_from_repository_and_apply_has_backup(self):
        step = next(s for s in STEPS if s['id'] == 'remaining-protocols')
        argv = command(step, PurePosixPath('/release'), PurePosixPath('/reports/step'), 'apply', PurePosixPath('/sources/modx.sql'))
        self.assertIn('/release/content/corrections/kvn-remaining-protocols-20261206.json', argv)
        self.assertIn('--apply', argv)
        self.assertIn('--backup-dir', argv)
        preview = command(step, PurePosixPath('/release'), PurePosixPath('/reports/step'), 'preview', PurePosixPath('/sources/modx.sql'))
        self.assertNotIn('--apply', preview)

    def test_creation_and_roster_dependencies_precede_consumers(self):
        order = {step['id']: index for index, step in enumerate(STEPS)}
        self.assertLess(order['astana-links'], order['astana-profiles'])
        tatars = next(s for s in STEPS if s['id'] == 'tatars-oul-profile')
        self.assertEqual(tatars['args'][:2], ['--slug', '4-tatarina'])
        self.assertIn('--revisions-only', tatars['args'])
        self.assertLess(order['membership-tags-initial'], order['transfer-rosters'])
        self.assertLess(order['transfer-rosters'], order['annotated-rosters'])
        self.assertLess(order['annotated-rosters'], order['membership-tags'])
        self.assertLess(order['vl-archive-modules'], order['vl-archive-protocols'])

    def test_blocked_preview_stops_before_apply_and_retains_evidence(self):
        spec = next(s for s in STEPS if s['id'] == 'remaining-protocols')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'backend/utils').mkdir(parents=True)
            (root / 'backend/scripts').mkdir()
            (root / 'backend/utils/database.py').write_text('')
            (root / 'backend/scripts/repair_kvn_archive_facts.py').write_text('')
            source = root / spec['files'][0]
            source.parent.mkdir(parents=True)
            source.write_text('{}')
            sql = root / 'source.sql'
            sql.write_text('-- test input')
            args = SimpleNamespace(repository_root=root, backend_root=None, sql=sql,
                                   report_dir=root / 'reports', start_at=None, apply=True, verify=False)

            def blocked_preview(argv, **kwargs):
                report = Path(argv[argv.index('--report') + 1])
                report.write_text(json.dumps({'unresolved': ['source changed']}))
                return SimpleNamespace(returncode=0, stdout='{}', stderr='')

            with patch('replay_december.STEPS', [spec]), patch.dict('os.environ', {
                'HUMORPEDIA_RELEASE_REHEARSAL': '1', 'DB_NAME': 'humorpedia_unified',
                'MONGO_URL': 'mongodb://labmongo:27017'
            }), patch('replay_december.subprocess.run', side_effect=blocked_preview) as process:
                with self.assertRaisesRegex(ValueError, 'unresolved'):
                    run(args)
            self.assertEqual(process.call_count, 1)
            self.assertNotIn('--apply', process.call_args.args[0])
            evidence = json.loads((args.report_dir / 'run.json').read_text(encoding='utf-8'))
            self.assertEqual(evidence['status'], 'blocked')
            self.assertTrue((args.report_dir / spec['id'] / 'preview.json').is_file())


if __name__ == '__main__':
    unittest.main()
