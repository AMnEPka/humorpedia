import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.show_video_sources import (  # noqa: E402
    ARCHIVE_SOURCES,
    normalize_playlist_url,
    normalize_video_url,
    parse_caption_text,
    validate_video_identity,
)


@pytest.mark.parametrize('title,expected', [
    ('КОНТАКТЫ #157 | Артём Гаус', 157),
    ('Контакты № 158 — Карина Нигай', 158),
    ('Громкий вопрос. Выпуск 106', 106),
    ('Громкий вопрос — 107-й выпуск', 107),
    ('Контакты, эпизод 159', 159),
    ('Contacts Episode 160', 160),
    ('Контакты выпуск №161', 161),
    ('Контакты в телефоне Артёма Гауса', None),
    ('Контакты на улице | Новогодний выпуск 2026 года', None),
    ('Контакты | 5 вопросов | 2026', None),
    ('Контакты №0', None),
    ('Контакты №100001', None),
    ('Контакты №12 и выпуск 13', None),
    ('Контакты №12–13', None),
    ('Контакты №12/13', None),
])
def test_explicit_episode_number_from_title(title, expected):
    from services.show_video_sources import episode_number_from_title
    assert episode_number_from_title(title) == expected


def test_contacts_catalog_preserves_site_anchor_and_numbers_only_regular_releases():
    import json
    from datetime import date
    from services import show_video_sources as sources
    catalog = json.loads(sources.CONTACTS_CATALOG.read_text(encoding='utf-8'))
    assert catalog['anchor']['episode_number'] == 93
    assert catalog['anchor']['guest'] == 'Олеся Иванченко'
    regular = [row for row in catalog['episodes'] if row['kind'] == 'regular']
    assert [row['episode_number'] for row in regular] == list(range(94, 144))
    dates = [date.fromisoformat(row['air_date']) for row in regular]
    assert dates == sorted(set(dates))
    assert dates[0] > date.fromisoformat(catalog['anchor']['air_date'])
    ids = set()
    for row in catalog['episodes']:
        assert row['air_date'] == min(source['published_on'] for source in row['sources'])
        if row['kind'] != 'regular':
            assert row['episode_number'] is None
        for source in row['sources']:
            source_id = (source['platform'], source['id'])
            assert source_id not in ids
            ids.add(source_id)


@pytest.mark.parametrize('video_id,title,number,air_date,has_warning', [
    ('-213802301_456241123', 'Контакты в телефоне Юли Паршуты', 136, '2026-02-18', False),
    ('-213802301_456241388', 'Контакты в телефоне Егора Шкреда', 143, '2026-09-30', False),
    ('-213802301_456239507', 'Контакты в телефоне Вали Карнавал', 95, '2023-08-23', False),
    ('-213802301_456239615', 'Контакты | 100 выпуск', None, '2023-11-01', True),
    ('-213802301_456241026', 'Контакты. Реванш | Андрей Бебуришвили', None, '2025-12-10', True),
    ('-213802301_456241058', 'Контакты в телефоне зрителей', None, '2025-12-24', True),
    ('-213802301_456241064', 'Контакты на улице | Новогодний выпуск', None, '2025-12-29', True),
    ('-213802301_999999999', 'Контакты №999', None, None, True),
])
def test_contacts_number_comes_from_catalog_not_title_or_playlist(video_id, title, number, air_date, has_warning):
    from services.show_video_sources import episode_numbering
    result = episode_numbering('kontakty', video_id, title)
    assert result['episode_number'] == number
    assert result['air_date'] == air_date
    assert bool(result['numbering_warning']) == has_warning


def test_other_show_keeps_explicit_title_number_without_using_contacts_catalog():
    from services.show_video_sources import episode_numbering
    result = episode_numbering('gromkiy-vopros', '-203677279_456242734', 'Громкий вопрос №106')
    assert result['episode_number'] == 106
    assert result['air_date'] is None


def test_official_playlist_urls_normalize_to_yt_dlp_form():
    assert normalize_playlist_url(
        "https://vkvideo.ru/video/playlist/-203677279_4"
    ) == "https://vkvideo.ru/playlist/-203677279_4"
    assert normalize_playlist_url(
        "https://vkvideo.ru/playlist/-213802301_1"
    ) == "https://vkvideo.ru/playlist/-213802301_1"


def test_archive_defaults_are_pinned_to_confirmed_owner_and_playlist():
    assert ARCHIVE_SOURCES["gromkiy-vopros"]["owner_id"] == -203677279
    assert ARCHIVE_SOURCES["gromkiy-vopros"]["playlist_id"] == 4
    assert ARCHIVE_SOURCES["kontakty"]["owner_id"] == -213802301
    assert ARCHIVE_SOURCES["kontakty"]["playlist_id"] == 1


def test_playlist_must_match_the_selected_pinned_archive():
    try:
        normalize_playlist_url("https://vkvideo.ru/playlist/-213802301_1", "gromkiy-vopros")
    except ValueError:
        pass
    else:
        raise AssertionError("accepted another archive's playlist")


def test_video_url_is_canonicalized_and_owner_is_checked_before_fetch():
    video = normalize_video_url("https://vkvideo.ru/video-203677279_456242734")
    assert video == "https://vkvideo.ru/video-203677279_456242734"
    assert validate_video_identity("gromkiy-vopros", video) == (
        "-203677279_456242734"
    )


def test_video_from_wrong_owner_or_untrusted_host_is_rejected():
    for url in (
        "https://vkvideo.ru/video-213802301_456242734",
        "https://example.com/video-203677279_456242734",
        "https://vkvideo.ru/video-203677279_456242734?list=secret",
    ):
        try:
            validate_video_identity("gromkiy-vopros", url)
        except ValueError:
            pass
        else:
            raise AssertionError(f"accepted untrusted video URL: {url}")


def test_caption_parser_handles_vtt_markup_and_json3():
    vtt = """WEBVTT

00:00:01.250 --> 00:00:03.500
<c>Вопрос: <b>кто</b>?</c>

00:00:04.000 --> 00:00:05.250
Ответ &amp; пояснение
"""
    assert parse_caption_text(vtt, "vtt") == [
        {"start": 1.25, "end": 3.5, "text": "Вопрос: кто?"},
        {"start": 4.0, "end": 5.25, "text": "Ответ & пояснение"},
    ]
    json3 = '{"events":[{"tStartMs":500,"dDurationMs":1200,"segs":[{"utf8":" Привет "},{"utf8":"мир"}]},{"tStartMs":2000,"segs":[{"utf8":"♪"}]}]}'
    assert parse_caption_text(json3, "json3") == [
        {"start": 0.5, "end": 1.7, "text": "Привет мир"}
    ]
