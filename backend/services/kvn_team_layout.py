"""Editorial order for the native KVN team template."""
from html import escape
import re

from services.html_text import parse_text


_HISTORY = re.compile(r"^история(?:\s|$)", re.I)
_ROSTER = re.compile(r"^состав(?:\s|$)", re.I)
_MEDIA = re.compile(r"<(?:img|video|iframe|audio|embed|object)\b", re.I)
_PROJECT_TITLES = {
    "сторонние проекты команды после/во время игры в квн",
    "сторонние проекты команды после или во время игры в квн",
    "участие членов команды в других проектах",
}


def _meaningful_html(value):
    return isinstance(value, str) and bool(_MEDIA.search(value) or parse_text(value)[0].strip())


def _group(title, anchor, modules, opening_html="", aliases=()):
    if not (modules or opening_html):
        return []
    parts = [f'<span id="{escape(key, quote=True)}"></span>' for key in aliases]
    parts.append(opening_html)
    anchors = {anchor, *aliases}
    for module in modules:
        data = module.get("data") or {}
        old_anchor = data.get("anchor_id") or "-".join((data.get("title") or "").lower().split())
        module_id = module.get("id")
        aliases = []
        for key in (old_anchor, f"section-{module_id}" if module_id else ""):
            if key and key not in anchors:
                anchors.add(key)
                aliases.append(f'<span id="{escape(key, quote=True)}"></span>')
        parts.append(f'<div>{"".join(aliases)}{data.get("content") or ""}</div>')
    return [{"type": "text_block", "data": {"title": title, "anchor_id": anchor, "content": "".join(parts)}}]


def arrange_kvn_team_modules(modules, author_history, fallback_intro=""):
    lead, chronology, roster, history, projects, other = [], [], [], [], [], []
    in_history = False
    may_take_lead = True
    for module in modules:
        kind = module.get("type")
        data = module.get("data") or {}
        if kind == "timeline":
            if data.get("events") or data.get("items"):
                chronology.append(module)
            continue
        if kind != "text_block":
            other.append(module)
            in_history = may_take_lead = False
            continue
        if not _meaningful_html(data.get("content")):
            continue
        title = (data.get("title") or "").strip()
        normalized_title = " ".join(title.lower().split())
        if may_take_lead and normalized_title in {"", "о команде"}:
            lead.append(module)
        elif _ROSTER.match(title):
            roster.append(module)
        elif _HISTORY.match(title) or (in_history and not title):
            history.append(module)
        elif normalized_title in _PROJECT_TITLES:
            projects.append(module)
        else:
            other.append(module)
        may_take_lead = False
        if title:
            in_history = bool(_HISTORY.match(title))

    if not lead and fallback_intro:
        lead.append({"type": "text_block", "data": {"content": f"<p>{escape(fallback_intro)}</p>"}})
    if roster:
        first = roster[0]
        roster[:1] = _group(first["data"]["title"], "roster", [first])
    return [
        *lead, *chronology, *roster,
        *_group("История команды", "history", history, author_history if _meaningful_html(author_history) else "",
                aliases=("p4-team-history",)),
        *_group("Сторонние проекты", "projects", projects, aliases=("section-team-projects",)), *other,
    ]
