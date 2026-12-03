#!/usr/bin/env python3
"""Ссылки участников и подтверждённые четвертьфинальные исправления ВУЛ-2007.

По умолчанию dry-run; --apply записывает проверенный план. --snapshot-dir читает
*-final, затем *-after или *-before.bson.gz. Другие сезоны и карточки не меняются.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import gzip
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.repair_kvn_lineups import apply_lineup_plan  # noqa: E402
from scripts.repair_kvn_team_links import write_report  # noqa: E402
from services.competitions import TeamLookup, build_participations, now_iso, stable_id  # noqa: E402

TARGET_ID = "8edba823-7938-4855-8a94-38114bde1cba"
TARGET_SLUG = "eshchyo-simferopol"
FOREIGN_ID = "35d50488-ab0a-4b90-b796-5c4b25e607bb"
FOREIGN_SLUG = "sbornaya-blagoveshhenska"
SEASON_ID = "014aad52-c142-53fe-b696-32008de24220"
PAGE_ID = "18205d28-2efb-48ad-a4af-5d930d9fc555"
PAGE_PATH = "kvn/vul/vul-2007"
ARCHIVE_MODULE_ID = "167c43ab-4924-4b27-9ce1-1ffb3692efda"
QUARTER_ARCHIVE_ID = "a3b5e300-aeaf-4445-a0d2-223dec81fb9b"
QUARTER_GAME_ID = "8a979191-bc78-5593-b8f3-305f982627c7"
QUARTER_TEAMS = (
    ("c8200b72-3017-4f71-af18-bf61d1caa6de", "nabla", "Набла (Львов)", "Львов"),
    ("55b761fc-a894-4dbe-a47a-ad40e77918e8", "goloseevo", "Голосеево (Киев)", "Киев"),
    ("d38e382d-31c7-4e5f-8754-95ee4e102b54", "prichem-zdes-my", "Причем здесь мы", "Мариуполь"),
    ("39b0ba18-eb69-48aa-994f-20f4e2bbebf8", "uletchiki-tsi", "Улетчики ТСИ", "Рига"),
    ("52b59208-7be7-485b-b081-1dfee5fde97d", "mymry", "Мымры (Москва)", "Москва"),
    ("e4ddfdab-4713-4b64-b70d-0f974a7b4743", "dinamo-tbilisi", "«Динамо» Тбилиси", "Тбилиси"),
)
DYNAMO_SOURCE = "https://dspace.nplg.gov.ge/bitstream/1234/217609/1/Svobodnaia_Gruzia_2007_N171-712.pdf#page=12"
GAMES = (
    (0, 0, 3, "903ca291-4a4b-5312-a331-89111a246a98", "Первая 1/8 финала", "Ещё Симферополь", 8, 4, True),
    (1, 1, 2, "ba21c0aa-25ba-507f-bb33-800fcdabe3c8", "Вторая 1/4 финала", "Ещё, Симферополь 12,8", 12.8, 3, True),
    (2, 0, 2, "963117d4-e9c1-5be4-bbd2-7db14466f184", "Первая 1/2 финала", "«Еще», г. Симферополь — 18,00", 18, 2, False),
)

ARCHIVE_PARTICIPANTS = (
    "Баламутки, Николаев", "В мужской бане женский день, Рязань", "Голосеево, Киев", "Дельфинарий, Пинск",
    "Динамо Тбилиси, Тбилиси", "Ереван-Элит, Ереван", "Еще, Симферополь", "Магадан - антикурорт, Магадан",
    "Менск, Минск", "Мымры, Москва", "Набла, Львов", "Причем здесь мы, Мариуполь",
    "Сборная Днепропетровска, Днепропетровск", "Сборная Донецка, Донецк", "Свердловск, Екатеринбург",
    "Сборная Германии", "Солнышко, Запорожье", "Улетчики ТСИ", "Университет, Харьков", "4-й этаж, Запорожье",
    "100%, Луганск", "Аляска, Киев", "Астана, Астана", "Политех, Киев", "Станция Спортивная, Москва",
)


class RepairError(ValueError):
    pass


class _ParticipantList(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items, self.current = [], None

    def handle_starttag(self, tag, attrs):
        if tag == "li":
            self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == "li" and self.current is not None:
            self.items.append(" ".join(" ".join(self.current).split()))
            self.current = None


def _results(document, legacy=False):
    root = document.get("season_data") or {} if legacy else document
    for stage in root.get("stages") or []:
        for game in stage.get("games") or []:
            yield from game.get("teams" if legacy else "results") or []


def _is_foreign(ref, legacy=False):
    slug, name = (ref.get("team_slug"), ref.get("team_name")) if legacy else (ref.get("slug"), ref.get("name"))
    return (str(ref.get("team_id")) == FOREIGN_ID or str(ref.get("legacy_team_id")) == FOREIGN_ID
            or slug == FOREIGN_SLUG or "благовещенск" in str(name or "").casefold())


def _value_at(document, path):
    value = document
    for part in path.split("."):
        if isinstance(value, list):
            value = value[int(part)]
        elif isinstance(value, dict) and part in value:
            value = value[part]
        else:
            return None, False
    return value, True


def _check_ref(ref, legacy, allowed_names, *, result=False, total=None, place=None, passed=None):
    sf, nf = ("team_slug", "team_name") if legacy and result else ("slug", "name")
    if ref.get(nf) not in allowed_names or ref.get(sf) not in (None, "", TARGET_SLUG):
        raise RepairError("Имя или slug участника изменились; требуется сверка")
    if ref.get("city") not in (None, "", "Симферополь") or ref.get("person_id"):
        raise RepairError("Город или тип участника противоречит симферопольской команде")
    for field in ("team_id", "legacy_team_id"):
        if ref.get(field) not in (None, "", TARGET_ID):
            raise RepairError("Найден чужой ID участника, включая возможного петербургского тёзку")
    if result and any(ref.get(key, False) != value for key, value in {
        "total": total, "place": place, "passed": passed, "is_additional": passed, "is_winner": False,
    }.items()):
        raise RepairError("Изменились места, суммы или статусы целевого результата")


def _repair_quarters(season, page, existing, lookup, put):
    """Неизвестные суммы не равны нулю; разделённое третье место не означает проход."""
    modules = [m for m in page.get("modules") or [] if m.get("id") == QUARTER_ARCHIVE_ID]
    if len(modules) != 1:
        raise RepairError("Не найден архивный протокол четвертьфиналов")
    source = (modules[0].get("data") or {}).get("content") or ""

    def archive_lines(heading):
        parts = re.findall(r"<h3\b[^>]*>\s*" + heading + r"\s*</h3>\s*<p\b[^>]*>(.*?)</p>", source, re.I | re.S)
        if len(parts) != 1:
            raise RepairError("Изменилась структура архивной четвертьфинальной игры")
        return [TeamLookup.name_key(html.unescape(re.sub(r"<[^>]*>", " ", line)))
                for line in re.split(r"<br\s*/?>", parts[0], flags=re.I) if re.sub(r"<[^>]*>", "", line).strip()]

    expected = ("1. Набла, Львов 15", "2. Голосеево, Киев", "3. При чем здесь мы, Мариуполь",
                "4. Улётчики ТСИ, Рига", "5. Мымры, Москва")
    if archive_lines("Третья игра") != [TeamLookup.name_key(line) for line in expected]:
        raise RepairError("Архив содержит новые оценки или другой состав третьего четвертьфинала")
    second = archive_lines("Вторая игра")
    if len(second) != 5 or any(second.count(TeamLookup.name_key(line)) != 1 for line in (
            "3. Ещё, Симферополь 12,8", "3. Динамо Тбилиси, Тбилиси 12,8")):
        raise RepairError("Не подтверждено разделённое третье место во втором четвертьфинале")
    if any(lookup.by_slug.get(row[1]) != row[0] for row in QUARTER_TEAMS):
        raise RepairError("Не подтверждены карточки четвертьфинальных участников")

    def validate(ref, identity, legacy, place, passed, total, *, unknown=False):
        tid, slug, name, city = identity
        sf, nf = ("team_slug", "team_name") if legacy else ("slug", "name")
        if (ref.get(sf) != slug or TeamLookup.name_key(ref.get(nf)) != TeamLookup.name_key(name)
                or ref.get("city") != city or ref.get("person_id") or ref.get("place") not in place
                or ref.get("passed", False) != passed or ref.get("is_additional", False)
                or ref.get("is_winner", False)):
            raise RepairError("Изменилась идентичность, место или статус четвертьфинального участника")
        if not legacy and ref.get("team_id") != tid:
            raise RepairError("Изменилась четвертьфинальная ссылка команды")
        if any(ref.get(key) not in (None, "", tid) for key in ("team_id", "legacy_team_id")):
            raise RepairError("Найден чужой ID четвертьфинального участника")
        value = ref.get("total")
        valid_total = (value is None or (not isinstance(value, bool) and value == 0)) if unknown else value == total
        if not valid_total:
            raise RepairError("Обнаружено ручное уточнение суммы; требуется сверка")

    patches = {}
    for gi, ri, identity, places, passed, total, patch in [
            *[(2, i, row, (i + 1,), i < 2, 15 if i == 0 else None, {} if i == 0 else {"total": None})
              for i, row in enumerate(QUARTER_TEAMS[:5])],
            (1, 3, QUARTER_TEAMS[5], (4, 3), False, 12.8, {"place": 3})]:
        game_id, name = (QUARTER_GAME_ID, "Третья 1/4 финала") if gi == 2 else (GAMES[1][3], "Вторая 1/4 финала")
        checked = []
        for document, legacy, collection in ((season, False, "seasons"), (page, True, "kvn")):
            root = document["season_data"] if legacy else document
            try:
                game = root["stages"][1]["games"][gi]
                ref = game["teams" if legacy else "results"][ri]
            except (KeyError, IndexError, TypeError):
                raise RepairError("Изменилась структура целевого четвертьфинала")
            if (game.get("name") != name or len(game.get("teams" if legacy else "results") or []) != 5
                    or (game.get("id") not in (None, game_id) if legacy else game.get("id") != game_id)):
                raise RepairError("Изменились ID или имя целевого четвертьфинала")
            validate(ref, identity, legacy, places, passed, total, unknown="total" in patch)
            checked.append(ref)
            prefix = "season_data." if legacy else ""
            path = f"{prefix}stages.1.games.{gi}.{'teams' if legacy else 'results'}.{ri}"
            for field, value in patch.items():
                put(collection, ref, path, field, value)
        if (checked[0].get("scores") or {}) != (checked[1].get("scores") or {}):
            raise RepairError("Поконкурсные оценки четвертьфинала расходятся между моделями")
        row_id = stable_id(SEASON_ID, "game", game_id, ri)
        old = existing.get(row_id)
        if old is not None:
            if (old.get("kind") != "game" or old.get("game_id") != game_id
                    or old.get("participant_key") != f"team:{identity[0]}"):
                raise RepairError("Изменилась производная строка четвертьфинального результата")
            validate(old, identity, False, places, passed, total, unknown="total" in patch)
            if (old.get("scores") or {}) != (checked[0].get("scores") or {}):
                raise RepairError("Есть ручное уточнение оценок в производном результате")
        if patch:
            patches[row_id] = patch
    return patches


def build_repair_plan(teams, seasons, pages, rows):
    report = {"version": 1, "repair": "vul_2007", "created_at": now_iso(), "mode": "dry_run", "status": "planned",
              "source_changes": [], "derived_changes": [], "unresolved": [], "applied": [],
              "cache_flush_required": False, "removed_participations": []}
    empty = lambda: {"report": report, "sources": [], "derived": [], "targets": []}
    try:
        by_id = {str(t["_id"]): t for t in teams}
        target = by_id.get(TARGET_ID)
        lookup = TeamLookup(teams)
        if (not target or target.get("show_id") or target.get("slug") != TARGET_SLUG
                or lookup.by_slug.get(TARGET_SLUG) != TARGET_ID
                or TeamLookup.name_key((target.get("facts") or {}).get("Город") or target.get("city")) != "симферополь"):
            raise RepairError("Не подтверждена существующая карточка «Ещё» из Симферополя")
        original = next((s for s in seasons if str(s["_id"]) == SEASON_ID), None)
        original_page = next((p for p in pages if str(p["_id"]) == PAGE_ID), None)
        if original is None or original_page is None:
            raise RepairError("Не найден сезон ВУЛ-2007 или его страница")
        if (original.get("page_path") != PAGE_PATH or original_page.get("full_path") != PAGE_PATH
                or original.get("year") != 2007 or original_page.get("season_data", {}).get("year") != 2007
                or original.get("tournament_slug") != "vul" or original.get("page_collection") != "kvn"
                or str(original.get("page_id")) != PAGE_ID):
            raise RepairError("Изменились идентичность или связь сезона со страницей")
        archive = [m for m in original_page.get("modules") or [] if m.get("id") == ARCHIVE_MODULE_ID]
        if len(archive) != 1:
            raise RepairError("Не найден локальный архивный состав участников")
        parser = _ParticipantList()
        parser.feed((archive[0].get("data") or {}).get("content") or "")
        expected_archive = {TeamLookup.name_key(name) for name in ARCHIVE_PARTICIPANTS}
        if len(parser.items) != 25 or {TeamLookup.name_key(name) for name in parser.items} != expected_archive:
            raise RepairError("Архивный список из 25 участников изменился; требуется сверка")
        season, page = copy.deepcopy(original), copy.deepcopy(original_page)
        changes = {"seasons": [], "kvn": []}

        def put(collection, container, path, field, value):
            full_path = f"{path}.{field}" if path else field
            before, exists = _value_at(original if collection == "seasons" else original_page, full_path)
            if exists and before == value:
                return
            container[field] = copy.deepcopy(value)
            changes[collection].append({"field": full_path, "before": copy.deepcopy(before), "after": copy.deepcopy(value),
                                        "existed_before": exists, "rule": "vul-2007-eshchyo-and-roster"})

        had_foreign = False
        for document, legacy, collection in ((season, False, "seasons"), (page, True, "kvn")):
            root, prefix = (document["season_data"], "season_data.") if legacy else (document, "")
            refs = root.get("all_teams" if legacy else "teams") or []
            selected = [ref for ref in refs if ref.get("slug") == TARGET_SLUG or str(ref.get("team_id")) == TARGET_ID]
            if len(selected) != 1:
                raise RepairError("Ожидалась ровно одна сезонная ссылка на «Ещё»")
            ref = selected[0]
            _check_ref(ref, legacy, {"Ещё Симферополь", "Ещё", "Еще"})
            ref.update(name="Ещё", slug=TARGET_SLUG, city="Симферополь")
            if not legacy or "team_id" in ref:
                ref["team_id"] = TARGET_ID
            foreign = [r for r in refs if _is_foreign(r)]
            if len(foreign) > 1:
                raise RepairError("Неоднозначная лишняя сезонная связь Благовещенска")
            if foreign:
                had_foreign = True
                f = foreign[0]
                if (f.get("slug") != FOREIGN_SLUG or f.get("name") != "Сборная Благовещенска"
                        or f.get("team_id") not in (None, "", FOREIGN_ID)):
                    raise RepairError("Сезонная ссылка Благовещенска изменилась")
            if any(_is_foreign(r, legacy) for r in _results(document, legacy)):
                raise RepairError("У Благовещенска появилась игровая запись; удаление связи запрещено")
            cleaned = [r for r in refs if r not in foreign]
            put(collection, root, prefix.rstrip("."), "all_teams" if legacy else "teams", cleaned)
            for si, gi, ri, game_id, game_name, old_name, total, place, passed in GAMES:
                try:
                    game = root["stages"][si]["games"][gi]
                    result = game["teams" if legacy else "results"][ri]
                except (KeyError, IndexError, TypeError):
                    raise RepairError("Изменилась структура одной из трёх игр")
                if game.get("name") != game_name or (game.get("id") not in (None, game_id) if legacy else game.get("id") != game_id):
                    raise RepairError("Изменились ID, имя или порядок целевой игры")
                _check_ref(result, legacy, {old_name, "Ещё", "Еще"}, result=True, total=total, place=place, passed=passed)
                path = f"{prefix}stages.{si}.games.{gi}.{'teams' if legacy else 'results'}.{ri}"
                fields = {"team_name" if legacy else "name": "Ещё", "team_slug" if legacy else "slug": TARGET_SLUG,
                          "team_id": TARGET_ID, "city": "Симферополь"}
                if not legacy:
                    fields["legacy_team_id"] = TARGET_ID
                for field, value in fields.items():
                    put(collection, result, path, field, value)
            listed = [r.get("slug") for r in cleaned]
            playing = {r.get("team_slug" if legacy else "slug") for r in _results(document, legacy)}
            if len(listed) != 25 or len(set(listed)) != 25 or set(listed) != playing or not all(listed):
                raise RepairError("Итоговые 25 сезонных участников не совпали с составом игравших")
        for si, gi, ri, *_ in GAMES:
            result = season["stages"][si]["games"][gi]["results"][ri]
            raw = page["season_data"]["stages"][si]["games"][gi]["teams"][ri]
            if (result.get("scores") or {}) != (raw.get("scores") or {}):
                raise RepairError("Оценки по конкурсам в canonical и raw расходятся")
        if page.get("team_ids") and FOREIGN_ID in page["team_ids"]:
            put("kvn", page, "", "team_ids", [value for value in page["team_ids"] if value != FOREIGN_ID])
        existing = {r["_id"]: r for r in rows if str(r.get("season_id")) == SEASON_ID}
        quarter_patches = _repair_quarters(season, page, existing, lookup, put)
        foreign_rows = [r for r in existing.values() if r.get("team_id") == FOREIGN_ID or r.get("participant_key") == f"team:{FOREIGN_ID}"]
        foreign_summary_id = stable_id(SEASON_ID, "season", f"team:{FOREIGN_ID}")
        if len(foreign_rows) > 1 or any(r["_id"] != foreign_summary_id or r.get("kind") != "season" or r.get("games_played") != 0 for r in foreign_rows):
            raise RepairError("Производное участие Благовещенска не является единственной пустой сезонной строкой")
        if had_foreign or foreign_rows:
            foreign_team = by_id.get(FOREIGN_ID)
            if (not foreign_team or foreign_team.get("show_id") or foreign_team.get("slug") != FOREIGN_SLUG
                    or str((foreign_team.get("facts") or {}).get("Год основания")) != "2020"):
                raise RepairError("Не подтверждена чужая карточка Благовещенска 2020 года")
        target_row_ids = {stable_id(SEASON_ID, "game", game_id, ri) for _, _, ri, game_id, *_ in GAMES}
        summary_id = stable_id(SEASON_ID, "season", f"team:{TARGET_ID}")
        target_row_ids.add(summary_id)
        generated = {r["_id"]: r for r in build_participations(season)}
        if not (target_row_ids | set(quarter_patches)).issubset(generated):
            raise RepairError("Не сформированы три игры и единый сезонный итог «Ещё»")
        expected = {}
        for key in sorted(target_row_ids):
            old = existing.get(key)
            fresh = generated[key]
            if old is None or key == summary_id:
                expected[key] = {**(old or {}), **fresh}
                continue
            if (old.get("kind") != "game" or old.get("game_id") != fresh["game_id"]
                    or old.get("team_id") not in (None, "", TARGET_ID) or old.get("person_id")):
                raise RepairError("Игровая строка «Ещё» относится к другому участнику или игре")
            identity = {field: fresh[field] for field in ("team_id", "participant_key", "name", "city", "slug")}
            expected[key] = {**old, **identity}
        for key, patch in quarter_patches.items():
            expected[key] = {**existing.get(key, generated[key]), **patch}
        placeholder_keys = {f"name:{name.strip().lower()}" for name in (GAMES[1][5], GAMES[2][5], "Ещё", "Еще")}
        placeholder_ids = {stable_id(SEASON_ID, "season", key): key for key in placeholder_keys}
        remove = list(foreign_rows)
        for row_id, participant_key in sorted(placeholder_ids.items()):
            row = existing.get(row_id)
            if row is None or row_id in generated:
                continue
            if row.get("kind") != "season" or row.get("participant_key") != participant_key or row.get("team_id") or row.get("person_id"):
                raise RepairError("Изменилась промежуточная сезонная строка участника")
            for key, value in row.items():
                if key not in generated[summary_id]:
                    if key in expected[summary_id] and expected[summary_id][key] != value:
                        raise RepairError("Конфликт дополнительных полей объединяемых сезонных итогов")
                    expected[summary_id][key] = copy.deepcopy(value)
            remove.append(row)
        upserts = [r for key, r in expected.items() if existing.get(key) != r]
        sources = []
        for collection, old, fixed in (("seasons", original, season), ("kvn", original_page, page)):
            if changes[collection]:
                sources.append({"collection": collection, "original": old, "fixed": fixed, "changes": changes[collection]})
                report["source_changes"].append({"collection": collection, "document_id": str(old["_id"]), "changes": changes[collection]})
        derived = [{"season": season, "upserts": upserts, "remove": remove, "existing": existing}] if upserts or remove else []
        if derived:
            report["derived_changes"].append({"season_id": SEASON_ID, "upsert_ids": [r["_id"] for r in upserts], "remove_ids": [r["_id"] for r in remove]})
        report["removed_participations"] = copy.deepcopy(remove)
        report["summary"] = {"source_documents": len(sources), "source_fields": sum(len(s["changes"]) for s in sources),
                              "derived_upserts": len(upserts), "derived_removals": len(remove), "participants": 25,
                              "games": 3, "unknown_quarter_totals": 4, "dinamo_shared_place": 3}
        report["evidence"] = {"quarter_archive_module": QUARTER_ARCHIVE_ID, "dinamo_shared_place_source": DYNAMO_SOURCE}
        targets = [target] + ([by_id[FOREIGN_ID]] if had_foreign or foreign_rows else []) + [by_id[row[0]] for row in QUARTER_TEAMS]
        return {"report": report, "sources": sources, "derived": derived, "targets": targets}
    except RepairError as exc:
        report["unresolved"].append({"path": PAGE_PATH, "reason": str(exc)})
        return empty()


async def main(args):
    db = None
    if args.snapshot_dir:
        if args.apply:
            raise ValueError("BSON-снимок доступен только для dry-run")
        import bson
        def load(collection):
            path = next((args.snapshot_dir / f"{collection}-{suffix}.bson.gz" for suffix in ("final", "after", "before")
                         if (args.snapshot_dir / f"{collection}-{suffix}.bson.gz").exists()), None)
            if path is None:
                raise FileNotFoundError(collection)
            return bson.decode_all(gzip.decompress(path.read_bytes()))
        teams, seasons, pages, rows = [load(c) for c in ("teams", "seasons", "kvn", "participations")]
    else:
        from dotenv import load_dotenv
        from utils.database import get_db
        load_dotenv()
        db = await get_db()
        teams = await db.teams.find({"$or": [{"_id": {"$in": [TARGET_ID, FOREIGN_ID, *[row[0] for row in QUARTER_TEAMS]]}}, {"slug": {"$in": [TARGET_SLUG, "eshchyo"]}}]}).to_list(None)
        seasons = await db.seasons.find({"_id": SEASON_ID}).to_list(None)
        pages = await db.kvn.find({"_id": PAGE_ID}).to_list(None)
        rows = await db.participations.find({"season_id": SEASON_ID, "kind": {"$in": ["season", "game"]}}).to_list(None)
    try:
        plan = build_repair_plan(teams, seasons, pages, rows)
        write_report(args.report, plan["report"])
        if args.apply:
            if plan["report"]["unresolved"]:
                raise ValueError("Применение заблокировано: проверьте JSON-отчёт")
            try:
                await apply_lineup_plan(db, plan, args.report)
            finally:
                if plan["report"]["cache_flush_required"]:
                    from services.cache import cache_service
                    await cache_service.invalidate_everywhere(db)
                    plan["report"]["cache_flush_required"] = False
                    plan["report"]["cache_flushed"] = True
                    write_report(args.report, plan["report"])
        print(json.dumps(plan["report"].get("summary", {"unresolved": plan["report"]["unresolved"]}), ensure_ascii=False))
    finally:
        if db is not None:
            from utils.database import close_db
            await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--snapshot-dir", type=Path)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args()))
