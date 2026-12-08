import copy
import unittest
from prepare_archives import insert_poll, validate_existing_poll

class PollPlacementTests(unittest.TestCase):
    def test_source_position_preserves_editorial_modules(self):
        first={'id':'a','type':'text_block','order':10,'data':{'content':'<p>Before</p>'}}
        last={'id':'b','type':'text_block','order':20,'data':{'content':'<p>After</p>'}}
        poll={'id':'p','type':'poll','data':{'poll_id':'legacy-poll-1'}}
        editorial={'id':'e','type':'quote','order':30,'data':{'text':'Keep'}}
        result=insert_poll([first,last,editorial],[first,poll,last],1,poll)
        self.assertEqual(['a','p','b','e'],[m['id']for m in result])
        self.assertEqual(first['data'],result[0]['data'])
        self.assertEqual(editorial['data'],result[-1]['data'])
        self.assertEqual(result,insert_poll(result,[first,poll,last],1,poll))

    def test_adjacent_polls_keep_source_order(self):
        first = {'id': 'a', 'type': 'text_block', 'order': 0, 'data': {'content': 'Before'}}
        last = {'id': 'b', 'type': 'text_block', 'order': 4, 'data': {'content': 'After'}}
        polls = [{'id': 'p' + str(i), 'type': 'poll', 'order': i,
                  'data': {'poll_id': 'legacy-poll-' + str(i)}} for i in range(1, 4)]
        source = [first, *polls, last]
        actual = [first, last]
        for i, poll in enumerate(polls, 1):
            actual = insert_poll(actual, source, i, poll)
        self.assertEqual(['a', 'p1', 'p2', 'p3', 'b'], [m['id'] for m in actual])

    def test_unknown_anchor_requires_resolution(self):
        with self.assertRaises(ValueError):
            insert_poll([{'id':'e','type':'text_block','data':{'content':'Editorial replacement'}}],[{'type':'text_block','data':{'content':'Before'}},{'type':'poll','data':{'poll_id':'p'}}],1,{'id':'p','type':'poll','data':{'poll_id':'p'}})

class PollArchiveGuardTests(unittest.TestCase):
    def setUp(self):
        self.expected = {'_id': 'legacy-poll-1', 'old_id': 1, 'question': 'Original question?',
                         'options': [{'id': 'a', 'text': 'Answer', 'historical_votes': 3}],
                         'status': 'published', 'archive_mode': True, 'show_results_before_vote': True}

    def test_changed_definition_is_rejected_without_mutation(self):
        mutations = {'question': 'Edited question?', 'old_id': 2, 'status': 'draft',
                     'options': [{'id': 'a', 'text': 'Answer', 'historical_votes': 99}]}
        for field, value in mutations.items():
            with self.subTest(field=field):
                current = {**copy.deepcopy(self.expected), field: value}
                before = copy.deepcopy(current)
                with self.assertRaises(ValueError):
                    validate_existing_poll(current, self.expected)
                self.assertEqual(before, current)

    def test_unchanged_definition_accepts_operational_timestamp(self):
        current = {**self.expected, 'updated_at': 'later'}
        validate_existing_poll(current, self.expected)


if __name__=='__main__':unittest.main()
