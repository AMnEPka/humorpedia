import copy
import hashlib
import unittest
from prepare_team_archives import ARCHIVE_TITLE, prepare
from prepare_team_links import journal
from reconcile_copy import rollback, strict_hash


def fixture():
    content = '<table><tr><td>2018</td><td>3 из 4</td></tr></table>'
    title = 'Список игр команды'
    module = {'id': 'm', 'type': 'text_block', 'title': '', 'visible': True,
              'order': {'$numberInt': '12'}, 'data': {'title': title, 'content': content, 'auto_generated': True}}
    rows = [{'kind': 'teams', 'document': {'_id': 't', 'slug': 'team', 'status': 'published', 'modules': [module]}},
            {'kind': 'seasons', 'document': {'_id': 's', 'status': 'draft'}}]
    audit = {'proposed_archives': [{'team_id': 't', 'team_slug': 'team', 'team_status': 'published',
                                  'module_id': 'm', 'module_index': 0, 'title': title,
                                  'content_sha256': hashlib.sha256(content.encode()).hexdigest()}]}
    return rows, audit


class TeamArchiveTests(unittest.TestCase):
    def test_title_only_preserves_source_status_content_order_and_exact_rollback(self):
        rows, audit = fixture(); before = copy.deepcopy(rows)
        output, count = prepare(rows, audit)
        self.assertEqual(1, count)
        self.assertEqual(before, rows)
        expected = copy.deepcopy(before)
        expected[0]['document']['modules'][0]['data']['title'] = ARCHIVE_TITLE
        self.assertEqual(expected, output)
        self.assertEqual((output, 0), prepare(output, audit))
        self.assertEqual(strict_hash(rows), strict_hash(rollback(output, journal(rows, output))))

    def test_rejects_source_content_identity_status_title_or_position_drift(self):
        for field in ('content', 'identity', 'status', 'title', 'position', 'type'):
            rows, audit = fixture(); team = rows[0]['document']; module = team['modules'][0]
            if field in ('content', 'title'): module['data'][field] = 'editorial change'
            elif field == 'identity': module['id'] = 'other'
            elif field == 'status': team['status'] = 'draft'
            elif field == 'position': audit['proposed_archives'][0]['module_index'] = -1
            else: module['type'] = 'other'
            with self.subTest(field=field), self.assertRaises(ValueError): prepare(rows, audit)

    def test_rejects_duplicate_approved_module_and_duplicate_document(self):
        rows, audit = fixture(); audit['proposed_archives'] *= 2
        with self.assertRaises(ValueError): prepare(rows, audit)
        rows, audit = fixture(); rows.append(copy.deepcopy(rows[0]))
        with self.assertRaises(ValueError): prepare(rows, audit)


if __name__ == '__main__':
    unittest.main()
