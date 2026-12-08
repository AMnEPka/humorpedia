import unittest
from build_registry import expected_metadata, module_text_expectations, public_text_modules


class RegistryMetadataTests(unittest.TestCase):
    def test_text_checks_keep_module_boundaries_and_inline_words(self):
        modules = [
            {'type': 'text_block', 'data': {'content': '<p>Team - ...</p>'}},
            {'type': 'text_block', 'data': {'title': 'History', 'content': '<p><em>и</em><em>менно</em> здесь &frac12; результата.</p>'}},
            {'type': 'text_block', 'visible': False, 'data': {'content': 'Hidden'}},
        ]
        self.assertEqual(['Team - ...', 'именно здесь ½ результата.'], module_text_expectations(modules))

    def test_block_boundaries_preserve_spaces_and_encoded_angle_brackets(self):
        modules = [{'type': 'text_block', 'data': {'content': '<p>&lt; сезон</p><p>Итоги <strong>2025</strong></p><script>Hidden</script>'}}]
        self.assertEqual(['< сезон Итоги 2025'], module_text_expectations(modules))

    def test_team_contract_replaces_only_legacy_games_module(self):
        archived = {'type': 'text_block', 'data': {'title': '  Список игр команды — архив', 'content': 'old games'}}
        ordinary = {'type': 'text_block', 'data': {'title': 'Другие выступления', 'content': 'retain'}}
        hidden = {'type': 'text_block', 'visible': False, 'data': {'content': 'hidden'}}
        document = {'_id': 'team', 'title': 'Team', 'modules': [archived, ordinary, hidden]}
        self.assertEqual([ordinary], public_text_modules(document, 'teams'))
        self.assertEqual([archived, ordinary], public_text_modules(document, 'articles'))
        self.assertEqual([archived, ordinary, hidden], document['modules'])
        self.assertEqual('team_participations', expected_metadata(document, 'teams', '/kvn/teams/a')['render_contract'])

    def test_structured_season_uses_current_contract_not_archived_modules(self):
        for season in ({}, {'stages': []}):
            actual = expected_metadata({'_id': 'season', 'title': 'Season', 'season_data': season},
                                       'kvn', '/kvn/league/season')
            self.assertEqual('structured_season', actual['render_contract'])

    def test_extended_json_object_id_matches_restored_bson_identity(self):
        identity = '69689b6886d41cb5cb0aa853'
        actual = expected_metadata({'_id': {'$oid': identity}, 'title': 'Season'}, 'kvn', '/kvn/vl-kvn/vl-2009')
        self.assertEqual(identity, actual['source_id'])

    def test_editorial_seo_title_is_distinct_from_visible_heading(self):
        actual = expected_metadata({'_id': 'x', 'title': 'Visible title',
                                    'seo': {'meta_title': 'Editorial SEO title'}}, 'articles', '/articles/a')
        self.assertEqual('Editorial SEO title | humorpedia.ru', actual['expected_html_title'])
        self.assertEqual('Visible title', actual['expected_h1'])

    def test_foreign_agent_marker_is_in_heading_and_preserves_existing_seo_suffix(self):
        actual = expected_metadata({'_id': 'x', 'title': 'Name', 'foreign_agent': True,
                                    'seo': {'meta_title': 'SEO | humorpedia.ru'}}, 'people', '/people/a')
        self.assertEqual('Name*', actual['expected_h1'])
        self.assertEqual('SEO | humorpedia.ru', actual['expected_html_title'])


if __name__ == '__main__':
    unittest.main()
