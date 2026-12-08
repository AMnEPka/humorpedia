import copy
import unittest
from prepare_legacy_aliases import prepare

BUILDERS = {'teams': lambda doc: '/kvn/teams/' + doc['slug']}


class LegacyAliasTests(unittest.TestCase):
    def setUp(self):
        self.rows = [{'kind': 'teams', 'document': {'_id': 'mongo-id', 'id': 'public-id',
                     'old_id': 7, 'slug': 'keepit0k', 'status': 'published',
                     'modules': [{'body': 'Editorial'}], 'old_urls': ['/previous.html']}}]
        self.registry = {'legacy': [{'old_id': 7, 'uri': '/kvn/team/keepIt0k/',
                         'location': '/kvn/teams/keepit0k', 'disposition': 'preserved', 'status': 301}]}

    def test_case_and_trailing_lookup_alias_preserve_editorial_document(self):
        before = copy.deepcopy(self.rows)
        result, changes = prepare(self.rows, self.registry, BUILDERS)
        self.assertEqual(['/previous.html', '/kvn/team/keepIt0k'], result[0]['document']['old_urls'])
        for field in ('_id', 'id', 'modules', 'slug', 'status'):
            self.assertEqual(before[0]['document'][field], result[0]['document'][field])
        self.assertEqual(before, self.rows)
        self.assertEqual(1, len(changes))
        self.assertEqual((result, []), prepare(result, self.registry, BUILDERS))

    def test_other_document_alias_is_not_overwritten(self):
        other = {'kind': 'teams', 'document': {'_id': 'other', 'old_id': 8, 'slug': 'other',
                 'status': 'published', 'old_urls': ['/kvn/team/keepIt0k']}}
        with self.assertRaisesRegex(ValueError, 'another document'):
            prepare([*self.rows, other], self.registry, BUILDERS)

    def test_unproved_source_identity_is_rejected(self):
        self.registry['legacy'][0]['old_id'] = 99
        with self.assertRaisesRegex(ValueError, 'identity'):
            prepare(self.rows, self.registry, BUILDERS)


if __name__ == '__main__':
    unittest.main()
