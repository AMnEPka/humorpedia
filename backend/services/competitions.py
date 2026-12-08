"""
Модель соревнований: турнир → сезон → этап → игра → результат участника.

Коллекции:
- tournaments     — турнир/лига/проект (Высшая лига КВН, ИГРА, …); participant_type: team | person
- seasons         — сезон турнира: список команд, победители, этапы, игры, результаты
- participations  — производная таблица для перекрёстных ссылок, пересобирается при сохранении сезона:
                    kind="season" — итог участника в сезоне, kind="game" — результат в конкретной игре

Источник истины — seasons; kvn.season_data и participations — проекции.
save_season фиксирует версию и журнал, season_projection безопасно повторяет проекции.
sync_from_kvn_page только инициализирует отсутствующий сезон; существующий не перезаписывает.
Старый PUT страницы — versioned адаптер, админка использует canonical season API.

Функции без БД (legacy_to_season, season_to_legacy, build_participations) покрыты тестами.
"""
from __future__ import annotations

import copy
import html
import logging
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any, Iterable, Optional

from bson import ObjectId
from fastapi import HTTPException

from services.memberships import PersonLookup, load_person_lookup, name_key
from services.editorial_colors import clean_editorial_fields
from services.show_teams import KVN_ONLY

logger = logging.getLogger(__name__)

SHOW_KVN = "kvn"
PARTICIPANT_TEAM = "team"
PARTICIPANT_PERSON = "person"

# Пространство имён для детерминированных UUID (повторная миграция не плодит дубликаты)
_NAMESPACE = uuid.UUID("5f0e3c1a-7b8d-4c2e-9a41-6d1f2b3c4e5f")

# Поля season_data, которые вычисляются при выдаче страницы и не хранятся в сезоне
_LEGACY_COMPUTED_KEYS = {"prev_season", "next_season"}

# Известные поля — остальное сохраняется в extra и возвращается при обратной конвертации
_SEASON_KNOWN = {
    "league_slug", "league_name", "year", "season_number", "intro_html", "description",
    "metadata", "hosts", "host", "editors", "jury", "extra_sections", "late_joined_teams",
    "all_teams", "winners", "stages",
} | _LEGACY_COMPUTED_KEYS
_STAGE_KNOWN = {"name", "order", "comment", "notes", "additional_teams", "additional_notes", "games"}
_GAME_KNOWN = {"id", "name", "order", "date", "date_raw", "host", "jury", "contests", "notes", "is_cancelled", "teams"}
_RESULT_KNOWN = {"team_id", "person_id", "team_slug", "team_name", "city", "place", "total", "scores", "passed", "is_winner", "is_additional"}
_TEAM_REF_KNOWN = {"slug", "name", "city", "person_id"}

KVN_LEAGUE_ORDER = {"vl-kvn": 10, "premier-liga": 20, "1l-kvn": 30, "ml-kvn": 40, "vul": 50}


def stable_id(*parts: Any) -> str:
    return str(uuid.uuid5(_NAMESPACE, ":".join(str(p) for p in parts)))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


_NO_EXPECTED_VERSION = object()


def _parse_version(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def version_matches(document: dict, expected: Optional[str]) -> bool:
    """Compare a client ISO version with a stored ISO string/BSON datetime."""
    if "updated_at" not in document:
        return expected is None
    actual = document["updated_at"]
    if expected is None:
        return actual is None
    actual_dt, expected_dt = _parse_version(actual), _parse_version(expected)
    return actual_dt == expected_dt if actual_dt and expected_dt else actual == expected


def version_filter(document: dict) -> dict:
    """Build a CAS filter using the exact value read from storage, not its JSON form."""
    if "updated_at" not in document:
        return {"updated_at": {"$exists": False}}
    if document["updated_at"] is None:
        return {"updated_at": {"$eq": None, "$exists": True}}
    return {"updated_at": document["updated_at"]}


def next_version(expected: Optional[str] = None) -> str:
    """Return a UTC ISO timestamp strictly newer than a supplied version."""
    now = datetime.now(timezone.utc)
    expected_dt = _parse_version(expected)
    if expected_dt and now <= expected_dt:
        now = expected_dt + timedelta(microseconds=1)
    return now.isoformat()


# ─── Нормализация ──────────────────────────────────────────────────────────────

_STAGE_DENOMINATOR = re.compile(r"\s*(\d+)")


def _stage_fraction(text: str) -> str:
    """Find the first numeric fraction without rescanning runs of digits."""
    for slash, char in enumerate(text):
        if char != '/':
            continue
        end = slash
        while end and text[end - 1].isspace():
            end -= 1
        start = end
        while start and text[start - 1].isdecimal():
            start -= 1
        denominator = _STAGE_DENOMINATOR.match(text, slash + 1)
        if start < end and denominator:
            return f"{text[start:end]}/{denominator.group(1)}"
    return ""


def stage_code(stage_name: str) -> str:
    """'1/8 финала' → '1/8', 'Полуфинал' → '1/2', 'Финал' → 'final', прочее → ''."""
    if not stage_name:
        return ""
    s = stage_name.strip().lower()
    fraction = _stage_fraction(s)
    if fraction:
        if "+" in s:  # комбинированный этап («1/8 + 1/4 финала»)
            return ""
        return fraction
    if "утешител" in s:
        return "consolation"
    if re.fullmatch(r"четвертьфинал(?:ы|а)?", s):
        return "1/4"
    if "финал" in s:
        return "1/2" if "полу" in s else "final"
    return ""


def year_from_text(text: str) -> Optional[int]:
    m = re.search(r"(19|20)\d{2}", text or "")
    return int(m.group(0)) if m else None


def to_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def to_number(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        number = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else number


def _extra(source: dict, known: set) -> dict:
    return {k: copy.deepcopy(v) for k, v in source.items() if k not in known}


class _CityText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        self.parts.append(' ')

    def handle_endtag(self, tag):
        self.parts.append(' ')


class TeamLookup:
    """Сопоставление ссылок на команды из данных сезона с коллекцией teams."""

    def __init__(self, teams: Iterable[dict] = ()):
        self.by_slug: dict[str, str] = {}
        self.slug_by_id: dict[str, str] = {}
        self.ids: set[str] = set()
        self.slug_ids: dict[str, set[str]] = {}
        self.name_ids: dict[str, set[str]] = {}
        self.city_by_id: dict[str, str] = {}
        for team in teams:
            if team.get("show_id"):
                continue
            team_id = str(team["_id"])
            self.ids.add(team_id)
            self.city_by_id[team_id] = self.name_key((team.get("facts") or {}).get("Город") or team.get("city"))
            if team.get("slug"):
                self.slug_ids.setdefault(team["slug"], set()).add(team_id)
                self.slug_by_id[team_id] = team["slug"]
            for name in [team.get("name"), team.get("title"), *(team.get("aliases") or [])]:
                key = self.name_key(name)
                if key:
                    self.name_ids.setdefault(key, set()).add(team_id)
        self.by_slug = {slug: next(iter(ids)) for slug, ids in self.slug_ids.items() if len(ids) == 1}

    @staticmethod
    def name_key(value: Any) -> str:
        """Только регистр, ё/е, кавычки, пунктуация и пробелы; без догадок о переименовании."""
        text = html.unescape(str(value or "")).casefold().replace("ё", "е")
        text = re.sub(r"[«»\"'„“”]", "", text)
        tokens = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE).split()
        return "".join(tokens) if tokens and all(len(t) == 1 for t in tokens) else " ".join(tokens)

    def link_evidence(self, slug: str, name: str) -> dict:
        slug_ids = self.slug_ids.get((slug or "").strip(), set())
        name_ids = self.name_ids.get(self.name_key(name), set())
        target = next(iter(slug_ids)) if len(slug_ids) == 1 else None
        matched_by = "name_or_alias"
        # Скобки убираются только при точном совпадении указанного города с карточкой.
        candidate = str(name or "").rstrip()
        prefix, opening, city = candidate[:-1].rpartition('(') if candidate.endswith(')') else ('', '', '')
        if not name_ids and target and opening and not any(char in city for char in '()'):
            parser = _CityText()
            parser.feed(html.unescape(city))
            parser.close()
            city = ''.join(parser.parts)
            if self.city_by_id.get(target) and self.name_key(city) == self.city_by_id[target]:
                name_ids = self.name_ids.get(self.name_key(prefix), set())
                matched_by = "name_or_alias_and_exact_city"
        reason = ("unknown_slug" if not slug_ids else "ambiguous_slug" if len(slug_ids) > 1
                  else "name_not_found" if not name_ids else "ambiguous_name" if len(name_ids) > 1
                  else "name_slug_disagree" if name_ids != slug_ids else "name_and_slug")
        return {"target_id": target if reason == "name_and_slug" else None, "reason": reason,
                "slug_candidates": sorted(slug_ids), "name_candidates": sorted(name_ids), "matched_by": matched_by}

    def slug_for(self, team_id: str) -> Optional[str]:
        return self.slug_by_id.get(team_id)

    def resolve(self, slug: str = "", team_id: str = "", name: str = "") -> Optional[str]:
        target = self.link_evidence(slug, name)["target_id"]
        if target:
            return target
        if team_id and team_id in self.ids:
            return team_id
        if slug and slug in self.by_slug:
            return self.by_slug[slug]
        return None


def plan_kvn_team_link_repairs(document: dict, lookup: TeamLookup, *, legacy: bool = False) -> tuple[dict, list, list]:
    """Точечный план ID-правок; имена, адреса, результаты и прочий контент не изменяются."""
    fixed = copy.deepcopy(document)
    changes, issues = [], []

    def check(ref: dict, path: str, *, result: bool = False):
        slug_field, name_field = (("team_slug", "team_name") if legacy and result else ("slug", "name"))
        slug, name = ref.get(slug_field) or "", ref.get(name_field) or ""
        fields = [key for key in ("team_id", "legacy_team_id") if key in ref and ref[key]]
        if not fields:
            return
        evidence = lookup.link_evidence(slug, name)
        target = evidence["target_id"]
        context = {"path": path, "slug": slug, "name": name, **evidence}
        if target:
            for field in fields:
                if str(ref[field]) != target:
                    changes.append({**context, "field": f"{path}.{field}", "before": ref[field], "after": target})
                    ref[field] = target
        elif slug and any(str(ref[field]) not in evidence["slug_candidates"] for field in fields):
            issues.append({**context, "ids": {field: ref[field] for field in fields}, "conflict_type": "id_slug_conflict"})
        elif slug and name and evidence["reason"] != "name_and_slug":
            issues.append({**context, "ids": {field: ref[field] for field in fields}, "id_slug_agree": True,
                           "conflict_type": "aligned_id_name_unconfirmed"})

    root = fixed.get("season_data") or {} if legacy else fixed
    prefix = "season_data." if legacy else ""
    for field in (("all_teams", "winners") if legacy else ("teams", "winners")):
        for index, ref in enumerate(root.get(field) or []):
            if isinstance(ref, dict):
                check(ref, f"{prefix}{field}.{index}")
    for si, stage in enumerate(root.get("stages") or []):
        for gi, game in enumerate(stage.get("games") or []):
            field = "teams" if legacy else "results"
            for ri, ref in enumerate(game.get(field) or []):
                check(ref, f"{prefix}stages.{si}.games.{gi}.{field}.{ri}", result=True)
    return fixed, changes, issues


def _team_ref(raw: Any, lookup: TeamLookup) -> dict:
    """Команда в списке сезона/победителях: строка (старый формат) или {slug, name, city}."""
    if isinstance(raw, str):
        raw = {"slug": raw, "name": raw}
    raw = raw or {}
    slug = (raw.get("slug") or "").strip()
    return {
        "team_id": None if raw.get("person_id") else lookup.resolve(slug=slug),
        **({"person_id": raw["person_id"]} if raw.get("person_id") is not None else {}),
        "slug": slug,
        "name": raw.get("name") or slug,
        "city": raw.get("city") or "",
        "had_city": "city" in raw,
        "extra": _extra(raw, _TEAM_REF_KNOWN),
    }


# ─── season_data (страница КВН) → сезон ────────────────────────────────────────

def legacy_to_season(page: dict, tournament: dict, lookup: TeamLookup) -> dict:
    """Построить документ сезона из страницы КВН с season_data. Без обращений к БД."""
    sd = page.get("season_data") or {}
    page_id = str(page["_id"])
    season_id = stable_id("kvn-page", page_id)

    year = to_int(sd.get("year")) or year_from_text(page.get("slug", "")) or year_from_text(page.get("full_path", ""))

    stages = []
    used_game_ids: set = set()
    for stage_index, raw_stage in enumerate(sd.get("stages") or []):
        games = []
        for game_index, raw_game in enumerate(raw_stage.get("games") or []):
            # id игры в данных бывает скопирован между этапами — внутренний id делаем уникальным,
            # исходный храним в legacy_id и возвращаем при обратной конвертации
            legacy_id = raw_game.get("id")
            game_id = legacy_id if legacy_id and legacy_id not in used_game_ids else stable_id(season_id, "game", stage_index, game_index)
            used_game_ids.add(game_id)
            results = []
            for raw in raw_game.get("teams") or []:
                slug = (raw.get("team_slug") or "").strip()
                results.append({
                    "team_id": lookup.resolve(slug=slug, team_id=raw.get("team_id") or "", name=raw.get("team_name") or ""),
                    "person_id": raw.get("person_id"),
                    "slug": slug,
                    "name": raw.get("team_name") or slug,
                    "city": raw.get("city") or "",
                    "place": to_int(raw.get("place")),
                    "total": to_number(raw.get("total")),
                    "scores": copy.deepcopy(raw.get("scores") or {}),
                    "passed": bool(raw.get("passed")),
                    "is_winner": bool(raw.get("is_winner")),
                    "is_additional": bool(raw.get("is_additional")),
                    "legacy_team_id": (lookup.link_evidence(slug, raw.get("team_name") or "")["target_id"]
                                       or raw.get("team_id")) if raw.get("team_id") is not None else None,
                    "extra": _extra(raw, _RESULT_KNOWN),
                })
            games.append({
                "id": game_id,
                "had_legacy_id": "id" in raw_game,
                "legacy_id": legacy_id,
                "name": raw_game.get("name") or "",
                "order": to_number(raw_game.get("order")) if raw_game.get("order") is not None else game_index + 1,
                "date": raw_game.get("date") or "",
                "date_raw": raw_game.get("date_raw"),
                "host": raw_game.get("host") or "",
                "jury": list(raw_game.get("jury") or []),
                "contests": list(raw_game.get("contests") or []),
                "notes": raw_game.get("notes") or "",
                "is_cancelled": raw_game.get("is_cancelled"),
                "results": results,
                "extra": _extra(raw_game, _GAME_KNOWN),
            })
        name = raw_stage.get("name") or ""
        stages.append({
            "id": stable_id(season_id, "stage", stage_index),
            "name": name,
            "code": stage_code(name),
            # order бывает дробным: 2.5 — утешительный этап между 1/4 и 1/2
            "order": to_number(raw_stage.get("order")) if raw_stage.get("order") is not None else stage_index + 1,
            "comment": raw_stage.get("comment") or "",
            "notes": raw_stage.get("notes") or "",
            "additional_teams": list(raw_stage.get("additional_teams") or []),
            "additional_notes": raw_stage.get("additional_notes") or "",
            "games": games,
            "extra": _extra(raw_stage, _STAGE_KNOWN),
        })

    return {
        "_id": season_id,
        "tournament_id": tournament["_id"],
        "tournament_slug": tournament["slug"],
        "show": tournament.get("show", SHOW_KVN),
        "participant_type": tournament.get("participant_type", PARTICIPANT_TEAM),
        "title": page.get("title") or page.get("name") or "",
        "slug": page.get("slug") or "",
        "year": year,
        "number": to_int(sd.get("season_number")),
        "page_collection": "kvn",
        "page_id": page_id,
        "page_path": (page.get("full_path") or "").lstrip("/"),
        "status": page.get("status") or "draft",
        "league_name": sd.get("league_name"),
        "intro_html": sd.get("intro_html"),
        "description": sd.get("description"),
        "metadata": copy.deepcopy(sd.get("metadata")) if "metadata" in sd else None,
        "hosts": copy.deepcopy(sd.get("hosts")) if "hosts" in sd else None,
        "host": sd.get("host"),
        "editors": copy.deepcopy(sd.get("editors")) if "editors" in sd else None,
        "jury": copy.deepcopy(sd.get("jury")) if "jury" in sd else None,
        "extra_sections": copy.deepcopy(sd.get("extra_sections")) if "extra_sections" in sd else None,
        "late_joined_teams": copy.deepcopy(sd.get("late_joined_teams")) if "late_joined_teams" in sd else None,
        "teams": [_team_ref(t, lookup) for t in sd.get("all_teams") or []],
        "winners": [_team_ref(t, lookup) for t in sd.get("winners") or []],
        "stages": stages,
        "legacy_keys": sorted(k for k in sd.keys() if k not in _LEGACY_COMPUTED_KEYS),
        "extra": _extra(sd, _SEASON_KNOWN),
    }


# ─── сезон → season_data (для страниц и старого редактора) ─────────────────────

def _legacy_team_ref(ref: dict) -> dict:
    out = {"slug": ref.get("slug") or "", "name": ref.get("name") or ""}
    if ref.get("city") or ref.get("had_city"):
        out["city"] = ref.get("city") or ""
    out.update(ref.get("extra") or {})
    if ref.get("person_id") is not None:
        out["person_id"] = ref["person_id"]
    return out


def season_to_legacy(season: dict, tournament_slug: Optional[str] = None) -> dict:
    """Обратная конвертация в формат season_data. Поля, которых не было в исходнике, не добавляются."""
    legacy_keys = set(season.get("legacy_keys") or [])

    def put(target: dict, key: str, value: Any, always: bool = False):
        if always or key in legacy_keys or value not in (None, "", [], {}):
            target[key] = value

    sd: dict = {}
    put(sd, "league_slug", tournament_slug or season.get("tournament_slug"), always=True)
    put(sd, "league_name", season.get("league_name"))
    put(sd, "year", season.get("year"), always=True)
    put(sd, "season_number", season.get("number"))
    for key in ("intro_html", "description", "metadata", "hosts", "host", "editors", "jury",
                "extra_sections", "late_joined_teams"):
        put(sd, key, season.get(key))
    sd["all_teams"] = [_legacy_team_ref(t) for t in season.get("teams") or []]
    sd["winners"] = [_legacy_team_ref(t) for t in season.get("winners") or []]

    stages = []
    for stage in season.get("stages") or []:
        games = []
        for game in stage.get("games") or []:
            teams = []
            for r in game.get("results") or []:
                entry = {
                    "team_slug": r.get("slug") or "",
                    "team_name": r.get("name") or "",
                    "place": r.get("place"),
                    "total": r.get("total"),
                    "scores": copy.deepcopy(r.get("scores") or {}),
                    "passed": bool(r.get("passed")),
                    "is_winner": bool(r.get("is_winner")),
                    "is_additional": bool(r.get("is_additional")),
                    "city": r.get("city") or "",
                }
                if r.get("legacy_team_id") is not None:
                    entry["team_id"] = r["legacy_team_id"]
                entry.update(r.get("extra") or {})
                if r.get("person_id") is not None:
                    entry["person_id"] = r["person_id"]
                teams.append(entry)
            legacy_game = {
                "name": game.get("name") or "",
                "order": game.get("order"),
                "date": game.get("date") or "",
                "contests": list(game.get("contests") or []),
                "jury": list(game.get("jury") or []),
                "host": game.get("host") or "",
                "notes": game.get("notes") or "",
                "teams": teams,
            }
            if game.get("had_legacy_id", True):  # старые игры — исходный id, новые — внутренний
                legacy_game["id"] = game["legacy_id"] if game.get("legacy_id") is not None else game.get("id")
            if game.get("date_raw") is not None:
                legacy_game["date_raw"] = game["date_raw"]
            if game.get("is_cancelled") is not None:
                legacy_game["is_cancelled"] = game["is_cancelled"]
            legacy_game.update(game.get("extra") or {})
            games.append(legacy_game)
        legacy_stage = {
            "name": stage.get("name") or "",
            "order": stage.get("order"),
            "notes": stage.get("notes") or "",
            "additional_teams": list(stage.get("additional_teams") or []),
            "additional_notes": stage.get("additional_notes") or "",
            "games": games,
        }
        if stage.get("comment"):
            legacy_stage["comment"] = stage["comment"]
        legacy_stage.update(stage.get("extra") or {})
        stages.append(legacy_stage)
    sd["stages"] = stages
    sd.update(season.get("extra") or {})
    return sd


# ─── Правка сезона через API ───────────────────────────────────────────────────

_SIMPLE_UPDATE_FIELDS = (
    "year", "number", "league_name", "intro_html", "description", "metadata", "host",
    "hosts", "editors", "jury", "extra_sections", "late_joined_teams",
)


def _resolve_ref(ref: dict, lookup: TeamLookup, participant_type: str) -> dict:
    if participant_type == PARTICIPANT_TEAM:
        ref["team_id"] = lookup.resolve(slug=ref.get("slug") or "", team_id=ref.get("team_id") or "", name=ref.get("name") or "")
        if ref.get("legacy_team_id") and lookup.link_evidence(ref.get("slug"), ref.get("name"))["target_id"]:
            ref["legacy_team_id"] = ref["team_id"]
        if ref["team_id"] and not ref.get("slug"):
            ref["slug"] = lookup.slug_for(ref["team_id"]) or ""
    return ref


def apply_season_update(season: dict, update: dict, lookup: TeamLookup) -> dict:
    """
    Применить правку (dict из SeasonUpdate с exclude_unset) к документу сезона.
    Ссылки на команды проверяются по коллекции teams: неизвестный team_id сбрасывается, slug дополняется.
    """
    season = copy.deepcopy(season)
    participant_type = season.get("participant_type", PARTICIPANT_TEAM)

    for field in _SIMPLE_UPDATE_FIELDS:
        if field in update:
            season[field] = update[field]
            if field != "year" and field != "number":
                legacy_keys = set(season.get("legacy_keys") or [])
                legacy_keys.add({"number": "season_number"}.get(field, field))
                season["legacy_keys"] = sorted(legacy_keys)

    for field in ("teams", "winners"):
        if field in update:
            season[field] = [_resolve_ref(dict(ref), lookup, participant_type) for ref in update[field] or []]

    if "stages" in update:
        stages = []
        used_game_ids: set = set()
        for stage_index, raw_stage in enumerate(update["stages"] or []):
            stage = dict(raw_stage)
            stage["id"] = stage.get("id") or str(uuid.uuid4())
            stage["code"] = stage_code(stage.get("name") or "")
            if stage.get("order") is None:
                stage["order"] = stage_index + 1
            games = []
            for game_index, raw_game in enumerate(stage.get("games") or []):
                game = dict(raw_game)
                if not game.get("id") or game["id"] in used_game_ids:
                    game["id"] = str(uuid.uuid4())
                    game.setdefault("had_legacy_id", True)
                used_game_ids.add(game["id"])
                if game.get("order") is None:
                    game["order"] = game_index + 1
                game["results"] = [
                    _resolve_ref(dict(result), lookup, participant_type) for result in game.get("results") or []
                ]
                games.append(game)
            stage["games"] = games
            stages.append(stage)
        season["stages"] = stages

    return season


def unresolved_participants(season: dict) -> list[dict]:
    """Участники без ссылки на сущность (для ручной привязки)."""
    out = []
    for ref in season.get("teams") or []:
        if not ref.get("team_id") and not ref.get("person_id"):
            out.append({"where": "teams", "slug": ref.get("slug"), "name": ref.get("name")})
    for ref in season.get("winners") or []:
        if not ref.get("team_id") and not ref.get("person_id"):
            out.append({"where": "winners", "slug": ref.get("slug"), "name": ref.get("name")})
    for stage in season.get("stages") or []:
        for game in stage.get("games") or []:
            for result in game.get("results") or []:
                if not result.get("team_id") and not result.get("person_id"):
                    out.append({
                        "where": "results", "stage": stage.get("name"), "game": game.get("name"),
                        "slug": result.get("slug"), "name": result.get("name"),
                    })
    return out


# ─── Перекрёстные ссылки ───────────────────────────────────────────────────────

def _participant_key(ref: dict) -> Optional[str]:
    if ref.get("team_id"):
        return f"team:{ref['team_id']}"
    if ref.get("person_id"):
        return f"person:{ref['person_id']}"
    if ref.get("slug"):
        return f"slug:{ref['slug']}"
    if ref.get("name"):
        return f"name:{ref['name'].strip().lower()}"
    return None


async def load_public_protocol_ids(db, page):
    stages = (page.get("season_data") or {}).get("stages") or []
    if not stages or not page.get("_id"):
        return []
    canonical = await db.seasons.find_one(
        {"page_collection": "kvn", "page_id": str(page["_id"])},
        {"stages.name": 1, "stages.games.id": 1, "stages.games.legacy_id": 1,
         "stages.games.date": 1, "stages.games.name": 1},
    )
    return public_protocol_ids(stages, (canonical or {}).get("stages") or [])


def public_protocol_ids(page_stages: list, season_stages: list) -> list[list]:
    """Match the displayed protocols to their canonical IDs without changing legacy data."""
    matrix = []
    for stage_index, stage in enumerate(page_stages):
        canonical_stage = season_stages[stage_index] if stage_index < len(season_stages) else {}
        games = canonical_stage.get("games") or []
        if stage.get("name") != canonical_stage.get("name"):
            games = []
        ids = []
        for i, game in enumerate(stage.get("games") or []):
            canonical = games[i] if i < len(games) else {}
            matches = (
                canonical.get("id")
                and (game.get("name") or "") == (canonical.get("name") or "")
                and (game.get("date") or "") == (canonical.get("date") or "")
                and (not game.get("id") or game["id"] in (canonical.get("legacy_id"), canonical["id"]))
            )
            ids.append(canonical["id"] if matches else None)
        matrix.append(ids)
    return matrix


def team_games_newest_first(games: list[dict], year) -> list[dict]:
    """Use tournament stage order; within each stage leave undated games in schedule slots."""
    # The stored order can be fractional (e.g. a consolation round between stages 2 and 3).
    stages = {}
    for game in games:
        key = (to_number(game.get("stage_order")), game.get("stage_id") or game.get("stage_name"))
        stages.setdefault(key, []).append(game)

    result = []
    year = to_int(year)
    for key in sorted(stages, key=lambda k: (k[0] is not None, k[0]), reverse=True):
        ordered = sorted(stages[key], key=lambda game: to_number(game.get("game_order")) or 0, reverse=True)
        dated = []
        slots = []
        for i, game in enumerate(ordered):
            try:
                played = date.fromisoformat(game.get("date") or "")
            except (ValueError, TypeError):
                continue
            # Some archive years are misprints. Real multi-year seasons can cross a calendar year.
            if year is None or abs(played.year - year) <= 1:
                dated.append((played, game))
                slots.append(i)
        dated.sort(key=lambda item: item[0], reverse=True)
        for i, (_, game) in zip(slots, dated):
            ordered[i] = game
        result.extend(ordered)
    return result


def build_participations(season: dict, people: Optional["PersonLookup"] = None) -> list[dict]:
    """
    Строки participations для сезона: по одной на результат в игре (kind=game),
    одна итоговая на участника сезона (kind=season) и по одной на человека в роли жюри/ведущего/редактора (kind=role).
    """
    base = {
        "tournament_id": season["tournament_id"],
        "tournament_slug": season.get("tournament_slug"),
        "show": season.get("show"),
        "season_id": season["_id"],
        "season_year": season.get("year"),
        "season_title": season.get("title"),
        "season_path": season.get("page_path"),
        "season_status": season.get("status"),
    }
    rows: list[dict] = []
    summary: dict[str, dict] = {}

    def summary_for(ref: dict) -> Optional[dict]:
        key = _participant_key(ref)
        if not key:
            return None
        if key not in summary:
            summary[key] = {
                **base,
                "_id": stable_id(season["_id"], "season", key),
                "kind": "season",
                "participant_key": key,
                "team_id": ref.get("team_id"),
                "person_id": ref.get("person_id"),
                "slug": ref.get("slug") or "",
                "name": ref.get("name") or "",
                "city": ref.get("city") or "",
                "in_season_list": False,
                "is_champion": False,
                "games_played": 0,
                "wins": 0,
                "best_stage_order": None,
                "best_stage_name": None,
                "best_stage_code": None,
                "last_stage_passed": False,
            }
        row = summary[key]
        for field in ("team_id", "person_id", "slug", "name", "city"):
            if not row.get(field) and ref.get(field):
                row[field] = ref[field]
        return row

    for ref in season.get("teams") or []:
        row = summary_for(ref)
        if row:
            row["in_season_list"] = True
    for ref in season.get("winners") or []:
        row = summary_for(ref)
        if row:
            row["is_champion"] = True

    for stage in season.get("stages") or []:
        for game in stage.get("games") or []:
            for index, result in enumerate(game.get("results") or []):
                key = _participant_key(result)
                if not key:
                    continue
                rows.append({
                    **base,
                    "_id": stable_id(season["_id"], "game", game["id"], index),
                    "kind": "game",
                    "participant_key": key,
                    "team_id": result.get("team_id"),
                    "person_id": result.get("person_id"),
                    "slug": result.get("slug") or "",
                    "name": result.get("name") or "",
                    "city": result.get("city") or "",
                    "stage_id": stage.get("id"),
                    "stage_order": stage.get("order"),
                    "stage_name": stage.get("name"),
                    "stage_code": stage.get("code"),
                    "game_id": game.get("id"),
                    "game_order": game.get("order"),
                    "game_name": game.get("name"),
                    "date": game.get("date") or "",
                    "place": result.get("place"),
                    "total": result.get("total"),
                    "scores": result.get("scores") or {},
                    "passed": result.get("passed", False),
                    "is_winner": result.get("is_winner", False),
                    "is_additional": result.get("is_additional", False),
                    "participants_count": len(game.get("results") or []),
                })
                row = summary_for(result)
                row["games_played"] += 1
                if result.get("place") == 1:
                    row["wins"] += 1
                stage_order = stage.get("order") or 0
                if row["best_stage_order"] is None or stage_order > row["best_stage_order"]:
                    row["best_stage_order"] = stage_order
                    row["best_stage_name"] = stage.get("name")
                    row["best_stage_code"] = stage.get("code")
                    row["last_stage_passed"] = bool(result.get("passed"))
                elif stage_order == row["best_stage_order"] and result.get("passed"):
                    row["last_stage_passed"] = True

    rows.extend(_role_rows(season, base, people))
    return list(summary.values()) + rows


ROLE_JURY = "jury"
ROLE_HOST = "host"
ROLE_EDITOR = "editor"


def _clean_person_name(value: Any) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    return re.sub(r"\s+", " ", text).strip(" ,;.")


def _role_rows(season: dict, base: dict, people: Optional["PersonLookup"]) -> list[dict]:
    """Строки kind=role: жюри, ведущие, редакторы сезона (по одной на человека и роль, со счётчиком игр)."""
    found: dict[tuple[str, str], dict] = {}

    def add(role: str, raw_name: Any, game: Optional[dict] = None):
        name = _clean_person_name(raw_name)
        key = name_key(name)
        if not key or len(name) > 60:
            return
        row = found.get((role, key))
        if row is None:
            person_id, matched_by = people.resolve(None, name) if people else (None, None)
            row = found[(role, key)] = {
                **base,
                "_id": stable_id(season["_id"], "role", role, key),
                "kind": "role",
                "role": role,
                "participant_key": f"person:{person_id}" if person_id else f"name:{key}",
                "person_id": person_id,
                "matched_by": matched_by,
                "team_id": None,
                "name": name,
                "name_key": key,
                "games_count": 0,
                "game_ids": [],
            }
        if game is not None and game.get("id") not in row["game_ids"]:
            row["game_ids"].append(game.get("id"))
            row["games_count"] += 1

    for name in season.get("jury") or []:
        add(ROLE_JURY, name)
    for name in season.get("hosts") or []:
        add(ROLE_HOST, name)
    if season.get("host"):
        add(ROLE_HOST, season["host"])
    for name in season.get("editors") or []:
        add(ROLE_EDITOR, name)
    for stage in season.get("stages") or []:
        for game in stage.get("games") or []:
            for name in game.get("jury") or []:
                add(ROLE_JURY, name, game)
            if game.get("host"):
                add(ROLE_HOST, game["host"], game)
    return list(found.values())


# ─── Работа с БД ───────────────────────────────────────────────────────────────

def page_filter(page_id: str) -> dict:
    """Фильтр страницы по строковому id (у части старых документов _id — ObjectId)."""
    candidates: list[Any] = [page_id]
    if ObjectId.is_valid(page_id):
        candidates.append(ObjectId(page_id))
    return {"_id": {"$in": candidates}}


async def load_team_lookup(db) -> TeamLookup:
    teams = await db.teams.find(KVN_ONLY, {"_id": 1, "slug": 1, "name": 1, "title": 1, "aliases": 1,
                                          "facts": 1, "city": 1}).to_list(None)
    return TeamLookup(teams)


def _league_slug_from_path(full_path: str) -> Optional[str]:
    parts = (full_path or "").strip("/").split("/")
    return parts[1] if len(parts) >= 3 and parts[0] == SHOW_KVN else None


async def ensure_kvn_tournament(db, league_slug: str) -> Optional[dict]:
    """Турнир для лиги КВН (страница kvn/<league_slug>). Создаётся при первом обращении."""
    existing = await db.tournaments.find_one({"show": SHOW_KVN, "slug": league_slug})
    if existing:
        return existing
    league_page = await db.kvn.find_one({"full_path": {"$in": [f"kvn/{league_slug}", f"/kvn/{league_slug}"]}})
    if not league_page:
        return None
    now = now_iso()
    doc = {
        "_id": stable_id("tournament", SHOW_KVN, league_slug),
        "show": SHOW_KVN,
        "slug": league_slug,
        "title": league_page.get("name") or league_page.get("title") or league_slug,
        "short_title": league_page.get("title") or league_slug,
        "participant_type": PARTICIPANT_TEAM,
        "team_type": SHOW_KVN,
        "page_collection": "kvn",
        "page_id": str(league_page["_id"]),
        "page_path": (league_page.get("full_path") or "").lstrip("/"),
        "order": KVN_LEAGUE_ORDER.get(league_slug, 100),
        "status": league_page.get("status") or "published",
        "created_at": now,
        "updated_at": now,
    }
    await db.tournaments.update_one({"_id": doc["_id"]}, {"$setOnInsert": doc}, upsert=True)
    return await db.tournaments.find_one({"_id": doc["_id"]})


async def save_season(
    db, season: dict, *, write_page: bool, people: Optional[PersonLookup] = None,
    lookup: Optional[TeamLookup] = None,
    expected_updated_at: Any = _NO_EXPECTED_VERSION,
    page_patch: Optional[dict] = None,
    expected_page_updated_at: Any = _NO_EXPECTED_VERSION,
) -> dict:
    """CAS-commit canonical season and persist an idempotent projection intent."""
    from services.season_projection import save_season_with_projection

    season = clean_editorial_fields(season)
    if season.get("show") == SHOW_KVN and any(season.get(key) for key in ("teams", "winners", "stages")):
        lookup = lookup or await load_team_lookup(db)
        season, _, _ = plan_kvn_team_link_repairs(season, lookup)
    return await save_season_with_projection(
        db, season, write_page=write_page, people=people, team_lookup=lookup,
        expected_updated_at=expected_updated_at, page_patch=page_patch,
        expected_page_updated_at=expected_page_updated_at,
    )


async def sync_from_kvn_page(
    db, page: dict, lookup: Optional[TeamLookup] = None, people: Optional[PersonLookup] = None
) -> Optional[dict]:
    """Initialize a missing canonical season from legacy data; never overwrite an existing one."""
    from services.kvn_page_format import is_modules_page, validate_modules_page

    if is_modules_page(page):
        await validate_modules_page(db, page)
        return None
    page_id = str(page["_id"])
    season_id = stable_id("kvn-page", page_id)
    existing = await db.seasons.find_one({"_id": season_id})
    if existing is not None:
        return existing
    league_slug = _league_slug_from_path(page.get("full_path", ""))
    if not page.get("season_data") or not league_slug:
        return None
    tournament = await ensure_kvn_tournament(db, league_slug)
    if not tournament:
        logger.warning(f"Нет страницы лиги kvn/{league_slug} для сезона {page.get('full_path')}")
        return None
    lookup = lookup or await load_team_lookup(db)
    season = legacy_to_season(page, tournament, lookup)
    return await save_season(db, season, write_page=False, people=people, lookup=lookup)


async def sync_kvn_pages(db, query: Optional[dict] = None, *, bootstrap: bool = False) -> dict:
    """Rebuild canonical projections; legacy-to-canonical initialization is opt-in."""
    from services.season_projection import rebuild_season_projection, retry_season_projection

    lookup = await load_team_lookup(db)
    people = await load_person_lookup(db)
    stats = {"pages": 0, "seasons": 0, "skipped": 0, "errors": []}
    base_query = {"$or": [{"season_data": {"$exists": True}}, {"page_format": "modules"}]}
    if query:
        base_query = {"$and": [base_query, query]}
    async for page in db.kvn.find(base_query):
        stats["pages"] += 1
        try:
            season_id = stable_id("kvn-page", str(page["_id"]))
            existing = await db.seasons.find_one({"_id": season_id})
            if existing is None:
                existing = await db.seasons.find_one({"page_collection": "kvn", "page_id": str(page["_id"])})
                if existing is not None:
                    season_id = existing["_id"]
            if existing is not None:
                if (existing.get("_projection")
                        and existing["_projection"].get("state") != "ready"):
                    season = await retry_season_projection(
                        db, season_id, existing.get("updated_at"), people=people,
                    )
                else:
                    season = await rebuild_season_projection(db, existing, people=people)
            elif bootstrap:
                season = await sync_from_kvn_page(db, page, lookup, people)
            else:
                season = None
        except Exception as e:  # одна битая страница не должна останавливать остальные
            stats["errors"].append(f"{page.get('full_path')}: {e}")
            logger.error(f"Competitions: ошибка синхронизации {page.get('full_path')}: {e}", exc_info=True)
            continue
        if season and season.get("projection_status") == "error":
            stats["errors"].append(f"{page.get('full_path')}: каноника сохранена, проекция требует retry")
            stats["skipped"] += 1
        else:
            stats["seasons" if season else "skipped"] += 1
    return stats


async def delete_season_for_page(db, page_id: str) -> None:
    season_id = stable_id("kvn-page", page_id)
    existing = await db.seasons.find_one({"_id": season_id})
    if existing and (existing.get("_write_claim")
                     or (existing.get("_projection") or {}).get("state") not in (None, "ready")):
        raise HTTPException(status_code=409, detail="Сезон обрабатывается или ожидает восстановления; удаление отклонено.")
    if existing:
        result = await db.seasons.delete_one({
            "_id": season_id,
            **version_filter(existing),
            "$or": [{"_write_claim": {"$exists": False}}, {"_write_claim": None}],
        })
        if result.deleted_count != 1:
            raise HTTPException(status_code=409, detail="Сезон изменён; повторите удаление.")
    await db.participations.delete_many({"season_id": season_id})


async def ensure_competitions_synced(db) -> None:
    """При старте: если сезонов ещё нет, а данные в страницах КВН есть — выполнить первичную миграцию."""
    try:
        if await db.seasons.estimated_document_count() > 0:
            return
        if not await db.kvn.find_one({"season_data": {"$exists": True}}, {"_id": 1}):
            return
        stats = await sync_kvn_pages(db, bootstrap=True)
        logger.info(f"Competitions: первичная синхронизация из страниц КВН: {stats}")
    except Exception as e:
        logger.error(f"Competitions: первичная синхронизация не удалась: {e}", exc_info=True)


async def create_competition_indexes(ensure_index, db) -> None:
    await ensure_index(db.tournaments, [("show", 1), ("slug", 1)], unique=True)
    await ensure_index(db.seasons, [("tournament_id", 1), ("year", 1)])
    await ensure_index(db.seasons, "page_id")
    # Each OR branch in team rename/detach must be indexed to avoid a collection scan.
    for path in ("teams", "winners", "stages.games.results"):
        for field in ("team_id", "slug"):
            await ensure_index(db.seasons, f"{path}.{field}")
    await ensure_index(db.participations, "season_id")
    await ensure_index(db.participations, [("team_id", 1), ("kind", 1), ("season_year", -1)])
    await ensure_index(db.participations, [("person_id", 1), ("kind", 1), ("season_year", -1)])
    await ensure_index(db.participations, [("slug", 1), ("kind", 1)])
    await ensure_index(db.participations, [("name_key", 1), ("kind", 1)], sparse=True)
