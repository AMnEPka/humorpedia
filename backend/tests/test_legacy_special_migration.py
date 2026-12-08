from copy import deepcopy

import pytest

from services.legacy_special_migration import with_archive_module, remap_collection
from models.modules import PageModule


def test_archive_append_preserves_original_fields_and_all_other_modules():
    source = {'_id': 'show1', 'title': 'Keep', 'views': 50, 'modules': [
        {'id': 'intro', 'type': 'text_block', 'order': 7, 'data': {'content': 'Intro', 'custom': True}}]}
    before = deepcopy(source)
    result = with_archive_module(source, 'gromkiy-vopros')
    assert source == before
    assert result['modules'][0] == source['modules'][0]
    assert result['modules'][1]['type'] == 'episode_archive'
    assert result['modules'][1]['data']['archive_key'] == 'gromkiy-vopros'
    assert result['views'] == 50 and result['title'] == 'Keep'
    assert with_archive_module(result, 'gromkiy-vopros') == result


def test_static_cards_replace_only_known_ultimate_call_and_keep_intro():
    source = {'_id': 'kvn1', 'modules': [{'id': 'intro', 'type': 'text_block', 'data': {
        'content': '<p>Original intro</p><div>[[$ultimate1]]</div>', 'custom': 'keep'}}]}
    cards = {'tabs': [{'id': 'top', 'groups': [{'title': 'Legends', 'cards': []}]}]}
    result = with_archive_module(source, 'ultimate', cards)
    assert result['modules'][0]['data']['content'] == '<p>Original intro</p><div></div>'
    assert result['modules'][0]['data']['custom'] == 'keep'
    assert {key: value for key, value in result['modules'][1]['data'].items() if key != '_legacy_source_hash'} == cards
    assert with_archive_module(result, 'ultimate', cards) == result


def test_changed_existing_import_is_not_overwritten():
    source = {'_id': 'a', 'modules': []}
    row = with_archive_module(source, 'ultimate', {'tabs': []})
    with pytest.raises(ValueError):
        with_archive_module(row, 'ultimate', {'tabs': [{'id': 'changed'}]})


def test_cards_map_paths_and_do_not_link_placeholders_or_script():
    collection = {'tabs': [{'groups': [{'cards': [
        {'name': 'A', 'image': 'images/a.jpg', 'url': 'https://humorpedia.ru/people/a.html'},
        {'name': 'B', 'image': 'images/b.jpg', 'url': '#'},
        {'name': 'C', 'image': 'images/c.jpg', 'url': 'javascript:alert(1)'}]}]}]}
    class Mapper:
        def map(self, value): return '/people/a' if value.endswith('a.html') else value
    result = remap_collection(collection, Mapper())
    cards = result['tabs'][0]['groups'][0]['cards']
    assert cards[0]['url'] == '/people/a'
    assert cards[0]['image'] == '/media/imported/images/a.jpg'
    assert cards[1]['url'] is None and cards[2]['url'] is None
    assert collection['tabs'][0]['groups'][0]['cards'][1]['url'] == '#'


@pytest.mark.parametrize('key,cards', [('gromkiy-vopros', None), ('ultimate', {'tabs': []})])
def test_import_provenance_survives_page_module_save_and_retry(key, cards):
    restored = with_archive_module({'_id': 'page', 'modules': []}, key, cards)
    saved = deepcopy(restored)
    saved['modules'] = [PageModule.model_validate(item).model_dump() for item in restored['modules']]
    assert with_archive_module(saved, key, cards) == saved
