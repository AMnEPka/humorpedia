import copy
import unittest
from prepare_team_links import prepare, journal
from reconcile_copy import rollback, strict_hash, normalized


def rebuild(season):
    ref = season['stages'][0]['games'][0]['results'][0]
    return [{'_id': 'summary-' + ref['team_id'], 'kind': 'season', 'season_id': 's', 'team_id': ref['team_id'], 'games': 1},
            {'_id': 'game-stable', 'kind': 'game', 'season_id': 's', 'team_id': ref['team_id'], 'participant_key': 'team:' + ref['team_id'], 'score': 2.5},
            {'_id': 'role', 'kind': 'role', 'person_id': 'must-not-replace-role'}]


def legacy(season):
    ref = season['stages'][0]['games'][0]['results'][0]
    return {'stages': [{'games': [{'teams': [{'team_id': ref['legacy_team_id']}]}]}]}


def fixture():
    ref = {'team_id': 'wrong', 'legacy_team_id': 'wrong', 'slug': 'right', 'name': 'Right'}
    season = {'_id': 's', 'status': 'published', 'page_id': 'p', 'stages': [{'games': [{'results': [ref]}]}]}
    page = {'_id': 'p', 'status': 'published', 'season_data': {'stages': [{'games': [{'teams': [{'team_id': 'wrong', 'team_slug': 'right', 'team_name': 'Right'}]}]}]}}
    rows = [{'kind': 'teams', 'document': {'_id': 'wrong', 'slug': 'wrong'}},
            {'kind': 'teams', 'document': {'_id': 'right', 'slug': 'right'}},
            {'kind': 'seasons', 'document': season}, {'kind': 'kvn', 'document': page}]
    rows += [{'kind': 'participations', 'document': p} for p in rebuild(season) if p['kind'] != 'role']
    rows[-1]['document']['score'] = {'$numberDouble': '2.5'}
    rows += [{'kind': 'participations', 'document': {'_id': 'role', 'kind': 'role', 'season_id': 's', 'person_id': 'editorial-person'}}]
    item = {'season_id': 's', 'path': ['stages', 0, 'games', 0, 'results', 0], 'before_team_id': 'wrong',
            'target_team_id': 'right', 'slug': 'right', 'name': 'Right', 'before_legacy_team_id': 'wrong',
            'linked_kvn_id': 'p', 'kvn_path': ['season_data', 'stages', 0, 'games', 0, 'teams', 0],
            'expected_page_team_id': 'wrong', 'expected_status': 'published', 'protected': False}
    return rows, {'candidates': [item]}


class TeamRepairTests(unittest.TestCase):
    def test_repairs_three_truth_fields_and_derived_rows_without_roles_or_raw_score_loss(self):
        rows, policy = fixture(); original = copy.deepcopy(rows)
        output, counts = prepare(rows, policy, rebuild, legacy)
        self.assertEqual(original, rows)
        self.assertEqual(1, counts['repaired_references'])
        by_id = {r['document']['_id']: r['document'] for r in output}
        self.assertNotIn('summary-wrong', by_id)
        self.assertIn('summary-right', by_id)
        self.assertEqual('right', by_id['game-stable']['team_id'])
        self.assertEqual({'$numberDouble': '2.5'}, by_id['game-stable']['score'])
        self.assertEqual('editorial-person', by_id['role']['person_id'])
        self.assertEqual(strict_hash(rows), strict_hash(rollback(output, journal(rows, output))))
        repeated, again = prepare(output, policy, rebuild, legacy)
        self.assertEqual(output, repeated); self.assertEqual(0, again['repaired_references'])

    def test_rejects_edited_reference_ambiguous_slug_and_protected_intent(self):
        for mode in ('edited', 'ambiguous', 'protected', 'claim'):
            rows, policy = fixture()
            if mode == 'edited': rows[2]['document']['stages'][0]['games'][0]['results'][0]['name'] = 'Editorial change'
            if mode == 'ambiguous': rows.append({'kind': 'teams', 'document': {'_id': 'duplicate', 'slug': 'right'}})
            if mode == 'protected': policy['candidates'][0]['protected'] = True
            if mode == 'claim': rows[3]['document']['_season_write_claim'] = {'owner': 'editor'}
            with self.subTest(mode=mode), self.assertRaises(ValueError): prepare(rows, policy, rebuild, legacy)

    def test_rejects_derived_drift_and_incomplete_previous_application(self):
        rows, policy = fixture(); rows[5]['document']['score'] = 99
        with self.assertRaises(ValueError): prepare(rows, policy, rebuild, legacy)
        rows, policy = fixture(); output, _ = prepare(rows, policy, rebuild, legacy)
        next(r['document'] for r in output if r['document']['_id'] == 'game-stable')['team_id'] = 'wrong'
        with self.assertRaises(ValueError): prepare(output, policy, rebuild, legacy)

    def test_rejects_wrong_legacy_round_trip(self):
        rows, policy = fixture()
        def broken(season):
            value = legacy(season); value['stages'][0]['games'][0]['teams'][0]['team_id'] = 'wrong'; return value
        with self.assertRaises(ValueError): prepare(rows, policy, rebuild, broken)


if __name__ == '__main__': unittest.main()
