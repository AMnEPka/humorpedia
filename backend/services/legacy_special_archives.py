"""Pure parsers for the three static special archives in the legacy MODX export."""

from __future__ import annotations

import re
from html import unescape
from html.parser import HTMLParser
from typing import Mapping


_CALL_START = "[["
_CALL_END = "]]"
_EPISODE_ARCHIVES = {
    "gromkiy-vopros": {
        "root": "vopros-core",
        "call": "vopros",
        "chunks": {
            "vopros_1-15", "vopros_16-30", "vopros_31-45", "vopros_46-60",
            "vopros_61-75", "vopros_76-90", "vopros_91-106",
        },
        "extra_prefix": "s",
        "extra_answer_prefix": "sa",
    },
    "kontakty": {
        "root": "kontakty",
        "call": "kontakt",
        "chunks": {
            "kontakt 1-20", "kontakt 21-40", "kontakt 41-60",
            "kontakt 61-80", "kontakt 81-100",
        },
        "extra_prefix": None,
        "extra_answer_prefix": None,
    },
}
_PARAM_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_-]*")
_SCRIPT = re.compile(
    r"<script(?=[\t\n\f\r />])[^>]*>.*?(?:</script(?=[\t\n\f\r />])[^>]*>|\Z)",
    re.IGNORECASE | re.DOTALL,
)
_H4 = re.compile(r"<h4\b[^>]*>(.*?)</h4\s*>", re.IGNORECASE | re.DOTALL)
_TAB_BUTTON = re.compile(
    r"<button\b[^>]*onclick\s*=\s*(['\"])\s*openCity\s*\(\s*event\s*,\s*"
    r"(['\"])(.*?)\2\s*\)\s*\1[^>]*>(.*?)</button\s*>",
    re.IGNORECASE | re.DOTALL,
)
_HREF = re.compile(r"<a\b[^>]*\bhref\s*=\s*(['\"])(.*?)\1", re.IGNORECASE | re.DOTALL)


class _TextOnlyParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def _plain_text(value: str) -> str:
    parser = _TextOnlyParser()
    parser.feed(value)
    parser.close()
    return unescape("".join(parser.parts)).strip()


def _script_spans(text: str) -> list[tuple[int, int]]:
    return [(match.start(), match.end()) for match in _SCRIPT.finditer(text)]


def _inside_span(offset: int, spans: list[tuple[int, int]], start_at: int) -> tuple[bool, int]:
    for index in range(start_at, len(spans)):
        start, end = spans[index]
        if offset < start:
            return False, index
        if start <= offset < end:
            return True, index + 1
    return False, len(spans)


def _call_end(text: str, start: int) -> int | None:
    index = start + len(_CALL_START)
    in_backticks = False
    while index < len(text) - 1:
        if text[index] == "`" and (index == 0 or text[index - 1] != "\\"):
            in_backticks = not in_backticks
            index += 1
            continue
        if not in_backticks and text.startswith(_CALL_END, index):
            return index
        index += 1
    return None


def _parse_call_body(body: str) -> tuple[str, dict[str, str]] | None:
    body = body.strip()
    if body.startswith("!"):
        body = body[1:].lstrip()
    if not body.startswith("$"):
        return None
    body = body[1:]

    query_at = body.find("?")
    if query_at < 0:
        return body.strip(), {}
    name = body[:query_at].strip()
    if not name:
        return None

    params: dict[str, str] = {}
    index = query_at + 1
    while index < len(body):
        while index < len(body) and (body[index].isspace() or body[index] == "&"):
            index += 1
        key_match = _PARAM_KEY.match(body, index)
        if not key_match:
            break
        key = key_match.group(0)
        index = key_match.end()
        while index < len(body) and body[index].isspace():
            index += 1
        if index >= len(body) or body[index] != "=":
            break
        index += 1
        while index < len(body) and body[index].isspace():
            index += 1

        if index < len(body) and body[index] == "`":
            index += 1
            value_start = index
            while index < len(body):
                if body[index] == "`" and body[index - 1] != "\\":
                    break
                index += 1
            value = body[value_start:index]
            if index < len(body):
                index += 1
        else:
            value_start = index
            while index < len(body) and not body[index].isspace() and body[index] != "&":
                index += 1
            value = body[value_start:index]
        params[key] = value
    return name, params


def parse_chunk_calls(text: str) -> list[dict]:
    """Return MODX chunk calls with decoded parameter boundaries and source offsets."""
    calls: list[dict] = []
    spans = _script_spans(text)
    span_index = 0
    cursor = 0
    while True:
        start = text.find(_CALL_START, cursor)
        if start < 0:
            break
        in_script, span_index = _inside_span(start, spans, span_index)
        if in_script:
            cursor = spans[span_index - 1][1]
            continue
        end = _call_end(text, start)
        if end is None:
            break
        parsed = _parse_call_body(text[start + 2:end])
        if parsed is not None:
            name, params = parsed
            calls.append({"name": name, "params": params, "offset": start})
        cursor = end + len(_CALL_END)
    return calls


def _is_blank(value: str | None) -> bool:
    return value is None or not value.strip() or value.strip() == "-"


def _integer(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value.strip())
    except (TypeError, ValueError):
        return None


def _question(
    params: Mapping[str, str],
    prefix: str,
    answer_prefix: str,
    number: int,
    round_name: str,
    warnings: list[str],
) -> dict | None:
    raw_text = params.get(f"{prefix}{number}", "")
    if _is_blank(raw_text):
        return None
    answer = params.get(f"{answer_prefix}{number}")
    if _is_blank(answer):
        answer = None
        warnings.append(f"answer_missing:{round_name}:{number}")
    return {
        "id": f"{round_name}-{number}",
        "round": round_name,
        "order": number,
        "text": _plain_text(raw_text),
        "answer": _plain_text(answer) if answer is not None else None,
        "start_seconds": None,
        "end_seconds": None,
    }


def parse_episode_archive(chunks: Mapping[str, str], archive_key: str) -> list[dict]:
    """Parse only the known legacy chunk chain for a question-based show archive."""
    spec = _EPISODE_ARCHIVES.get(archive_key)
    if spec is None:
        raise ValueError(f"unsupported legacy archive: {archive_key}")

    root_calls = parse_chunk_calls(chunks.get(spec["root"], ""))
    ordered_chunks = [
        call["name"] for call in root_calls
        if call["name"] in spec["chunks"] and call["name"] in chunks
    ]
    episodes: list[dict] = []
    for chunk_name in ordered_chunks:
        call_index = 0
        for call in parse_chunk_calls(chunks[chunk_name]):
            if call["name"] != spec["call"]:
                continue
            params = call["params"]
            warnings: list[str] = []
            episode_number = _integer(params.get("num"))
            if episode_number is None:
                warnings.append("episode_number_missing_or_invalid")

            raw_guest = params.get("fio", "")
            link_match = _HREF.search(raw_guest)
            guest_url = unescape(link_match.group(2)).strip() if link_match else None
            guest = _plain_text(raw_guest)
            if not guest:
                warnings.append("guest_missing")

            questions: list[dict] = []
            for number in range(1, 100):
                question = _question(params, "q", "a", number, "main", warnings)
                if question:
                    questions.append(question)
            extra_prefix = spec["extra_prefix"]
            extra_answer_prefix = spec["extra_answer_prefix"]
            if extra_prefix and extra_answer_prefix:
                for number in range(1, 100):
                    question = _question(
                        params, extra_prefix, extra_answer_prefix, number, "extra", warnings
                    )
                    if question:
                        questions.append(question)

            episodes.append({
                "_id": f"legacy:{archive_key}:{chunk_name}:{call_index}",
                "episode_number": episode_number,
                "guest": guest,
                "guest_url": guest_url,
                "questions": questions,
                "source_url": None,
                "origin": "legacy",
                "legacy_source": {
                    "chunk": chunk_name,
                    "call_index": call_index,
                    "params": dict(params),
                },
                "warnings": warnings,
            })
            call_index += 1
    return episodes


_ULTIMATE_TABS = {
    "top": "ultimate_top",
    "vl2023": "ultimate_vl2023",
    "vl2022": "ultimate_vl2022",
    "rest": "ultimate_rest",
}


def _tab_definitions(root: str) -> list[tuple[str, str]]:
    tabs = []
    for match in _TAB_BUTTON.finditer(root):
        tab_id = match.group(3).strip()
        title = _plain_text(match.group(4))
        if tab_id and title and tab_id in _ULTIMATE_TABS:
            tabs.append((tab_id, title))
    return tabs


def _cards_by_group(source: str, fallback_title: str) -> list[dict]:
    events: list[tuple[int, str, object]] = []
    for match in _H4.finditer(source):
        title = _plain_text(match.group(1))
        if title:
            events.append((match.start(), "heading", title))
    for call in parse_chunk_calls(source):
        if call["name"] == "ultimate_adder":
            events.append((call["offset"], "card", call["params"]))
    events.sort(key=lambda event: event[0])

    groups: list[dict] = []
    current: dict | None = None
    for _offset, kind, value in events:
        if kind == "heading":
            current = {"title": value, "cards": []}
            groups.append(current)
            continue
        if current is None:
            current = {"title": fallback_title, "cards": []}
            groups.append(current)
        params = value
        raw_name = params.get("fio", "")
        card = {
            "name": _plain_text(raw_name),
            "image": params.get("image") or None,
            "url": params.get("link") or None,
        }
        current["cards"].append(card)
    return groups


def parse_ultimate_collection(chunks: Mapping[str, str]) -> dict:
    """Build the static Ultimate Team tabs from its known legacy chunk chain."""
    root = chunks.get("ultimate1", "")
    tabs = []
    for tab_id, title in _tab_definitions(root):
        chunk_name = _ULTIMATE_TABS[tab_id]
        if chunk_name not in chunks:
            continue
        tabs.append({
            "id": tab_id,
            "title": title,
            "groups": _cards_by_group(chunks[chunk_name], title),
        })
    return {"tabs": tabs}
