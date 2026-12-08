"""Pure migration conversion checks; no database import is executed."""
import importlib.util
from pathlib import Path


spec = importlib.util.spec_from_file_location(
    'import_person_full', Path(__file__).resolve().parents[2] / 'migration' / 'import_person_full.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_social_links_keep_profiles_and_video_query_parameters():
    assert module.extract_social_links({
        'table-vk': '<a href="http://vk.com/club123">ВК</a>',
        'table-ig': 'https://www.instagram.com/profile/',
        'table-youtube': '<a href="https://m.youtube.com/watch?v=123&amp;list=456">Видео</a>',
    }) == {
        'vk': 'https://vk.com/club123',
        'instagram': 'https://www.instagram.com/profile',
        'youtube': 'https://www.youtube.com/watch?v=123&list=456',
    }


def test_absent_or_unrelated_social_links_are_not_imported():
    assert module.extract_social_links({}) == {}
    assert module.extract_social_links({'table-vk': 'https://example.org/profile'}) == {}
