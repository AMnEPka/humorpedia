"""Pure helpers for the two approved VK Video archives.

This module intentionally uses only the Python standard library so the offline
preparation script can import it without loading the web application.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from urllib.parse import urlsplit


ARCHIVE_SOURCES = {
    "gromkiy-vopros": {
        "owner_id": -203677279,
        "playlist_id": 4,
        "playlist_title": "Громкий вопрос",
        "sample_video_id": "-203677279_456242734",
    },
    "kontakty": {
        "owner_id": -213802301,
        "playlist_id": 1,
        "playlist_title": "Контакты в телефоне",
        "sample_video_id": "-213802301_456241388",
    },
}

_PLAYLIST_PATH = re.compile(r"^/(?:video/)?playlist/(-?\d+)_(\d+)/?$")
_VIDEO_PATH = re.compile(r"^/video(-?\d+)_(\d+)/?$")
_VTT_TIME = re.compile(r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})")
_TAG = re.compile(r"<[^>]*>")
CONTACTS_CATALOG = Path(__file__).resolve().parents[1] / 'data' / 'kontakty_episode_catalog.json'
_EPISODE_FORWARD = re.compile(
    r"(?:№|(?<!\w)#|\b(?:выпуск|эпизод|episode|ep\.?)(?:\s*[:№#])?)\s*([0-9]{1,6})(?!\w)", re.I)
_EPISODE_REVERSE = re.compile(
    r"(?<!\w)([0-9]{1,6})(?:\s*[-‑]?\s*(?:й|ый|ой))?\s+(?:выпуск|эпизод|episode)\b", re.I)


def episode_number_from_title(title: str | None) -> int | None:
    """Read explicit episode labels only; never infer from dates/playlist order."""
    if not isinstance(title, str):
        return None
    numbers = set()
    for pattern in (_EPISODE_FORWARD, _EPISODE_REVERSE):
        for match in pattern.finditer(title):
            tail = title[match.end():]
            if re.match(r"\s*[-–—/]\s*[0-9]", tail):
                return None  # A multi-episode range cannot identify one episode.
            if re.match(r"\s*(?:год\w*\b|г\.)", tail, re.I):
                continue
            number = int(match.group(1))
            if not 1 <= number <= 100000:
                return None
            numbers.add(number)
    return next(iter(numbers)) if len(numbers) == 1 else None


def episode_numbering(archive_key: str, video_id: str, title: str | None = None) -> dict:
    """Resolve site numbering independently of model guesses and playlist order."""
    if archive_key != 'kontakty':
        return {'episode_number': episode_number_from_title(title), 'air_date': None,
                'numbering_basis': 'title', 'numbering_warning': None}
    catalog = json.loads(CONTACTS_CATALOG.read_text(encoding='utf-8'))
    for episode in catalog['episodes']:
        if any(source['platform'] == 'vk' and source['id'] == video_id for source in episode['sources']):
            return {'episode_number': episode['episode_number'], 'air_date': episode['air_date'],
                    'numbering_basis': 'site_catalog',
                    'numbering_warning': None if episode['kind'] == 'regular' else
                        'Спецвыпуск: исключён из нумерации обычных выпусков с одним гостем.'}
    return {'episode_number': None, 'air_date': None, 'numbering_basis': 'site_catalog',
            'numbering_warning': 'Номер не определён: выпуск отсутствует в сверенном каталоге продолжения после №93. Требуется сверка источников; порядок плейлиста не является номером.'}


def _archive(archive_key: str) -> dict:
    try:
        return ARCHIVE_SOURCES[archive_key]
    except KeyError as exc:
        raise ValueError(f"unsupported archive key: {archive_key}") from exc


def _trusted_vk_url(value: str):
    if not isinstance(value, str):
        raise ValueError("URL must be a string")
    parsed = urlsplit(value.strip())
    if parsed.scheme != "https" or parsed.hostname != "vkvideo.ru" or parsed.port:
        raise ValueError("URL must use https://vkvideo.ru")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("URL credentials, query, and fragment are not accepted")
    return parsed


def normalize_playlist_url(value: str, archive_key: str | None = None) -> str:
    """Canonicalize the legacy ``/video/playlist`` form and validate identity."""
    parsed = _trusted_vk_url(value)
    match = _PLAYLIST_PATH.fullmatch(parsed.path)
    if not match:
        raise ValueError("not a supported VK Video playlist URL")
    owner, playlist = map(int, match.groups())
    if archive_key is not None:
        source = _archive(archive_key)
        if (owner, playlist) != (source["owner_id"], source["playlist_id"]):
            raise ValueError("playlist does not match the pinned archive source")
    return f"https://vkvideo.ru/playlist/{owner}_{playlist}"


def default_playlist_url(archive_key: str) -> str:
    source = _archive(archive_key)
    return f"https://vkvideo.ru/playlist/{source['owner_id']}_{source['playlist_id']}"


def normalize_video_url(value: str) -> str:
    """Return a canonical VK video URL; owner authorization is separate."""
    parsed = _trusted_vk_url(value)
    match = _VIDEO_PATH.fullmatch(parsed.path)
    if not match:
        raise ValueError("not a supported VK Video URL")
    owner, video = match.groups()
    return f"https://vkvideo.ru/video{int(owner)}_{int(video)}"


def validate_video_identity(archive_key: str, value: str) -> str:
    """Validate the exact pinned owner and return VK's ``owner_video`` id."""
    source = _archive(archive_key)
    canonical = normalize_video_url(value)
    match = _VIDEO_PATH.fullmatch(urlsplit(canonical).path)
    assert match is not None
    owner, video = match.groups()
    if int(owner) != source["owner_id"]:
        raise ValueError("video owner does not match the pinned archive source")
    return f"{int(owner)}_{video}"


def _time_seconds(value: str) -> float:
    match = _VTT_TIME.fullmatch(value.strip())
    if not match:
        raise ValueError(f"unsupported caption timestamp: {value}")
    hours, minutes, seconds, millis = match.groups()
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(millis) / 1000


def _clean_caption(value: str) -> str:
    value = _TAG.sub("", value)
    value = html.unescape(value).replace("\u200b", "")
    value = re.sub(r"\s+", " ", value).strip()
    if not value or value in {"♪", "♫"}:
        return ""
    return value


def parse_caption_text(content: str, fmt: str) -> list[dict]:
    """Parse yt-dlp VTT or YouTube/VK JSON3 captions into timestamped text."""
    fmt = fmt.lower().lstrip(".")
    segments: list[dict] = []
    if fmt == "json3":
        try:
            document = json.loads(content)
            events = document.get("events", []) if isinstance(document, dict) else None
        except (TypeError, json.JSONDecodeError) as exc:
            raise ValueError("invalid json3 caption data") from exc
        if not isinstance(events, list):
            raise ValueError("invalid json3 caption events")
        for event in events:
            text = _clean_caption("".join(str(seg.get("utf8", "")) for seg in event.get("segs", [])))
            if not text:
                continue
            start = float(event.get("tStartMs", 0)) / 1000
            duration = event.get("dDurationMs")
            segments.append({"start": start, "end": start + float(duration) / 1000 if duration is not None else None, "text": text})
        return segments
    if fmt != "vtt":
        raise ValueError("caption format must be vtt or json3")

    lines = content.lstrip("\ufeff").splitlines()
    index = 0
    while index < len(lines):
        timing = lines[index].strip()
        index += 1
        if "-->" not in timing:
            continue
        left, right = (part.strip().split()[0] for part in timing.split("-->", 1))
        try:
            start, end = _time_seconds(left), _time_seconds(right)
        except ValueError:
            continue
        text_lines = []
        while index < len(lines) and lines[index].strip():
            text_lines.append(lines[index])
            index += 1
        text = _clean_caption(" ".join(text_lines))
        if text:
            segments.append({"start": start, "end": end, "text": text})
    return segments
