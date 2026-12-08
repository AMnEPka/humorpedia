#!/usr/bin/env python3
"""Точечное восстановление протоколов Премьер-2025 и ВЛ-2026.

По умолчанию dry-run; запись — только --apply. --snapshot-dir читает BSON-снимок.
После записи общий кэш обновляется автоматически.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import gzip
import hashlib
import json
import math
import sys
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.repair_kvn_lineups import apply_lineup_plan  # noqa: E402
from scripts.repair_kvn_team_links import write_report  # noqa: E402
from services.competitions import TeamLookup, build_participations, legacy_to_season, now_iso, to_number  # noqa: E402

DEFAULT_PACKAGE = Path(__file__).resolve().parents[1] / "data" / "kvn_protocols_2025_2026.json"
ALLOWED = {"kvn/premier-liga/pl-2025": "final", "kvn/vl-kvn/vl-2026": "qualifications"}
SCORE_CORRECTION_TEAMS = {
    "43047616-f401-5121-a336-7397a11b1176": ["ne-kipiwui", "spikl"],
    "08b7200c-abe7-59aa-8ce0-292d1601da1a": ["oborovich", "leon-killer"],
}
SEMIFINAL_CONTESTS = ["Приветствие", "Разминка", "Музыкальный номер", "10 шуток про", "Домашнее задание"]


class ProtocolError(ValueError):
    pass


class _Table(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], [], None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []

    def handle_data(self, text):
        if self.cell is not None:
            self.cell.append(text)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join(" ".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row:
            self.rows.append(self.row)
            self.row = []


def _verify_archive(spec, page):
    modules = {m.get("id"): m for m in page.get("modules") or []}
    if any(module_id not in modules for module_id in spec["hide_module_ids"]):
        raise ProtocolError("Не найден один из трёх доказанных архивных блоков")
    guards = {guard["id"]: guard["sha256"] for guard in spec["archive_module_guards"]}
    if set(guards) != set(spec["hide_module_ids"]):
        raise ProtocolError("Не все скрываемые архивные блоки подтверждены пакетом")
    for module_id, expected_hash in guards.items():
        value = {k: modules[module_id].get(k) for k in ("title", "type", "data")}
        if hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest() != expected_hash:
            raise ProtocolError("Архивный блок изменился после сверки; скрытие запрещено")
    source = next(s for s in spec["sources"] if s.get("module_id"))
    parser = _Table()
    parser.feed((modules[source["module_id"]].get("data") or {}).get("content") or "")
    expected = spec["game"]["teams"]
    if len(parser.rows) != len(expected) + 1:
        raise ProtocolError("Архивная таблица не совпала с числом участников пакета")
    if parser.rows[0][2:-1] != spec["game"]["contests"]:
        raise ProtocolError("Изменились конкурсы архивной таблицы")
    for cells, result in zip(parser.rows[1:], expected):
        if len(cells) != len(spec["game"]["contests"]) + 3:
            raise ProtocolError("Изменилась структура строки архивной таблицы")
        numbers = [result["place"], *[result["scores"][c] for c in spec["game"]["contests"]], result["total"]]
        if TeamLookup.name_key(cells[1]) != TeamLookup.name_key(result["team_name"]) or [to_number(c) for c in [cells[0], *cells[2:]]] != numbers:
            raise ProtocolError("Архивные места, команды или оценки отличаются от утверждённого пакета")
        if abs(sum(result["scores"].values()) - result["total"]) > 0.001:
            raise ProtocolError("Сумма оценок финала не совпала с итогом")


def _core_game(game, legacy=False):
    out = {k: copy.deepcopy(game.get(k)) for k in ("id", "name", "date", "host", "jury", "contests")}
    fields = ("team_id", "team_slug", "team_name", "city", "place", "total", "scores", "passed", "is_winner", "is_additional") if legacy else (
        "team_id", "slug", "name", "city", "place", "total", "scores", "passed", "is_winner", "is_additional", "legacy_team_id")
    out["results"] = [{k: copy.deepcopy(r.get(k)) for k in fields} for r in game.get("teams" if legacy else "results") or []]
    return out


def _editorial_notes(current, spec):
    if not isinstance(current, str):
        raise ProtocolError("Не найдены исходные editorial_notes")
    for replacement in spec["replacements"]:
        before, after = replacement["before"], replacement["after"]
        if before in current:
            if current.count(before) != 1:
                raise ProtocolError("Неоднозначная подстановка editorial_notes")
            current = current.replace(before, after)
        elif current.count(after) != 1:
            raise ProtocolError("Утверждение editorial_notes изменилось; требуется сверка")
    if hashlib.sha256(current.encode("utf-8")).hexdigest() != spec["after_sha256"]:
        raise ProtocolError("editorial_notes не совпали с исправленным исходным JSON")
    return current


def _score_protocol(spec, game):
    protocol = spec.get("protocol")
    if protocol is None:
        return None
    if spec["id"] != "7506d390-295f-520c-b030-c8098c0dc0f3":
        raise ProtocolError("Оценки разрешено дополнять только второму полуфиналу ВЛ-2026")
    contests, results = protocol.get("contests"), protocol.get("results") or []
    if not contests or game.get("contests") != contests or len(set(contests)) != len(contests):
        raise ProtocolError("Изменились конкурсы второго полуфинала")
    if [row.get("slug") for row in results] != spec["slugs"]:
        raise ProtocolError("Изменился порядок строк подтверждённого протокола")
    for row in results:
        scores = row.get("scores")
        if not isinstance(scores, dict) or set(scores) != set(contests):
            raise ProtocolError("Подтверждённый протокол должен содержать все конкурсные оценки")
        values = [row.get("total"), *scores.values()]
        if any(type(value) not in (int, float) or not math.isfinite(value) or value < 0 for value in values):
            raise ProtocolError("Оценки и итог должны быть конечными неотрицательными числами")
        if abs(sum(scores.values()) - row["total"]) > 0.001:
            raise ProtocolError("Сумма конкурсных оценок не совпала с итогом второго полуфинала")
    return results


def _guarded_score_corrections(spec, game):
    corrections = spec.get("score_corrections")
    if corrections is None:
        return {}
    expected_slugs = SCORE_CORRECTION_TEAMS.get(spec["id"])
    results = corrections.get("results") or []
    if expected_slugs is None or [row.get("slug") for row in results] != expected_slugs:
        raise ProtocolError("Коррекция оценок разрешена только подтверждённым строкам полуфинала")
    if corrections.get("contests") != SEMIFINAL_CONTESTS or game.get("contests") != SEMIFINAL_CONTESTS:
        raise ProtocolError("Изменились конкурсы исправляемого полуфинала")
    for row in results:
        for state in ("before", "after"):
            value = row.get(state) or {}
            scores = value.get("scores")
            if set(value) != {"scores", "total"} or not isinstance(scores, dict) or set(scores) != set(SEMIFINAL_CONTESTS):
                raise ProtocolError("Коррекция должна содержать точные исходные и итоговые оценки")
            numbers = [value["total"], *scores.values()]
            if any(type(n) not in (int, float) or not math.isfinite(n) or n < 0 for n in numbers):
                raise ProtocolError("Оценки коррекции должны быть конечными неотрицательными числами")
            if abs(sum(scores.values()) - value["total"]) > 0.001:
                raise ProtocolError("Сумма оценок коррекции не совпала с итогом")
        changed = {contest for contest in SEMIFINAL_CONTESTS if row["before"]["scores"][contest] != row["after"]["scores"][contest]}
        if changed != {"Разминка"}:
            raise ProtocolError("Коррекция разрешена только оценке разминки и её итогу")
    return {row["slug"]: row for row in results}


def build_protocol_plan(package, teams, seasons, pages, rows, people=None):
    if package.get("version") != 1:
        raise ValueError("Неподдерживаемый пакет протоколов")
    if len({s["path"] for s in package["seasons"]}) != len(package["seasons"]):
        raise ValueError("Повторяется сезон в пакете")
    if any(ALLOWED.get(s["path"]) != s.get("operation") for s in package["seasons"]):
        raise ValueError("Команда ограничена финалом Премьер-2025 и проходами ВЛ-2026")
    report = {"version": 1, "repair": "kvn_protocols_2025_2026", "created_at": now_iso(), "mode": "dry_run",
              "status": "planned", "source_changes": [], "derived_changes": [], "unresolved": [], "applied": [],
              "cache_flush_required": False, "package_sha256": hashlib.sha256(json.dumps(package, ensure_ascii=False, sort_keys=True).encode()).hexdigest()}
    season_by_id, page_by_id = {str(s["_id"]): s for s in seasons}, {str(p["_id"]): p for p in pages}
    lookup, teams_by_id = TeamLookup(teams), {str(t["_id"]): t for t in teams}
    sources, derived, target_ids = [], [], set()
    for spec in package["seasons"]:
        try:
            original_season, original_page = season_by_id.get(spec["season_id"]), page_by_id.get(spec["page_id"])
            if original_season is None or original_page is None:
                raise ProtocolError("Не найден сезон или его страница")
            if original_season.get("page_path", "").strip("/") != spec["path"] or original_page.get("full_path", "").strip("/") != spec["path"]:
                raise ProtocolError("Путь сезона или страницы изменился")
            if str(original_season.get("page_id")) != spec["page_id"] or original_season.get("page_collection") != "kvn":
                raise ProtocolError("Связь сезона со страницей изменилась")
            season, page = copy.deepcopy(original_season), copy.deepcopy(original_page)
            changes = {"seasons": [], "kvn": []}

            def put(collection, container, path, field, value):
                if field in container and container[field] == value:
                    return
                before, exists = copy.deepcopy(container.get(field)), field in container
                container[field] = copy.deepcopy(value)
                changes[collection].append({"field": f"{path}.{field}" if path else field, "before": before,
                                            "after": copy.deepcopy(value), "existed_before": exists, "rule": spec["key"]})

            index = spec["stage_index"]
            if len(season.get("stages") or []) <= index or len((page.get("season_data") or {}).get("stages") or []) <= index:
                raise ProtocolError("Не найден ожидаемый этап")
            stage, raw_stage = season["stages"][index], page["season_data"]["stages"][index]
            if stage.get("id") != spec["stage_id"] or any(s.get("name") not in spec["expected_stage_names"] for s in (stage, raw_stage)):
                raise ProtocolError("Изменились ID, имя или порядок этапа")
            stage_path, raw_path = f"stages.{index}", f"season_data.stages.{index}"
            local_targets = set()
            if spec["operation"] == "final":
                _verify_archive(spec, page)
                for result in spec["game"]["teams"]:
                    if lookup.by_slug.get(result["team_slug"]) != result["team_id"] or result["team_id"] not in teams_by_id:
                        raise ProtocolError(f"Не подтверждена карточка команды {result['team_slug']}")
                    local_targets.add(result["team_id"])
                if {r["team_slug"] for r in spec["game"]["teams"] if r["is_winner"]} != set(spec["winner_slugs"]):
                    raise ProtocolError("Чемпионы пакета не совпали с протоколом")
                if {r.get("slug") for r in season.get("winners") or []} != set(spec["winner_slugs"]):
                    raise ProtocolError("Победители сезона отличаются от подтверждённого финала")
                winners, raw_winners = season.get("winners") or [], page["season_data"].get("winners") or []
                identity = lambda refs: [{k: ref.get(k) or "" for k in ("slug", "name", "city")} for ref in refs]
                if any(not isinstance(ref, dict) for ref in raw_winners) or identity(winners) != identity(raw_winners):
                    raise ProtocolError("Победители canonical и raw не совпали")
                if len(winners) != len(spec["winner_slugs"]):
                    raise ProtocolError("Количество победителей сезона отличается от пакета")
                for winner, raw_winner in zip(winners, raw_winners):
                    expected_id = lookup.by_slug.get(winner.get("slug"))
                    if not expected_id or str(winner.get("team_id")) != expected_id or raw_winner.get("team_id") not in (None, "", expected_id):
                        raise ProtocolError("Не подтверждена ссылка победителя canonical/raw")
                temporary = {**page, "season_data": {"year": 2025, "stages": [{"name": "Финал", "games": [spec["game"]]}]}}
                tournament = {"_id": season["tournament_id"], "slug": season["tournament_slug"], "show": "kvn"}
                game = legacy_to_season(temporary, tournament, lookup)["stages"][0]["games"][0]
                for old_stage, new_game, legacy in ((stage, game, False), (raw_stage, spec["game"], True)):
                    existing = old_stage.get("games") or []
                    if existing and (len(existing) != 1 or _core_game(existing[0], legacy) != _core_game(new_game, legacy)):
                        raise ProtocolError("Этап уже содержит другой протокол; перезапись запрещена")
                    if not existing:
                        put("kvn" if legacy else "seasons", old_stage, raw_path if legacy else stage_path, "games", [new_game])
                put("seasons", stage, stage_path, "name", "Финал")
                put("seasons", stage, stage_path, "code", "final")
                put("kvn", raw_stage, raw_path, "name", "Финал")
                for mi, module in enumerate(page.get("modules") or []):
                    if module.get("id") in spec["hide_module_ids"]:
                        put("kvn", module, f"modules.{mi}", "visible", False)
            else:
                if len(stage.get("games") or []) != spec["expected_game_count"] or len(raw_stage.get("games") or []) != spec["expected_game_count"]:
                    raise ProtocolError("Количество полуфиналов отличается от подтверждённых трёх")
                for gi, game_spec in enumerate(spec["games"]):
                    for current_stage, legacy in ((stage, False), (raw_stage, True)):
                        game = current_stage["games"][gi]
                        field, slug_field = ("teams", "team_slug") if legacy else ("results", "slug")
                        if game.get("id") != game_spec["id"] or game.get("date") != game_spec["date"]:
                            raise ProtocolError("Изменились дата, ID или порядок полуфинала")
                        results = game.get(field) or []
                        if [r.get(slug_field) for r in results] != game_spec["slugs"]:
                            raise ProtocolError("Изменился состав или порядок участников полуфинала")
                        protocol = _score_protocol(game_spec, game)
                        corrections = _guarded_score_corrections(game_spec, game)
                        for ri, result in enumerate(results):
                            slug = result[slug_field]
                            target_id = lookup.by_slug.get(slug)
                            if not target_id or (not legacy and str(result.get("team_id")) != target_id):
                                raise ProtocolError(f"Не подтверждена игровая ссылка {slug}")
                            for id_field in ("team_id", "legacy_team_id"):
                                if result.get(id_field) not in (None, "") and str(result[id_field]) != target_id:
                                    raise ProtocolError(f"Чужой {id_field} у участника {slug}; требуется сверка ссылки")
                            if result.get("is_winner"):
                                raise ProtocolError(f"В полуфинале у {slug} появилась отдельная отметка победителя")
                            local_targets.add(target_id)
                            path = f"{raw_path if legacy else stage_path}.games.{gi}.{field}.{ri}"
                            if protocol:
                                approved = protocol[ri]
                                if result.get("place") != approved["place"] or result.get("total") != approved["total"]:
                                    raise ProtocolError(f"Место или итог второго полуфинала изменились у {slug}")
                                if result.get("scores") not in ({}, approved["scores"]):
                                    raise ProtocolError(f"У {slug} уже есть другие конкурсные оценки")
                                put("kvn" if legacy else "seasons", result, path, "scores", approved["scores"])
                            if slug in corrections:
                                correction = corrections[slug]
                                current = {key: result.get(key) for key in ("scores", "total")}
                                if result.get("place") != correction["place"] or current not in (correction["before"], correction["after"]):
                                    raise ProtocolError(f"Оценки, итог или место {slug} изменились; коррекция запрещена")
                                for key in ("scores", "total"):
                                    put("kvn" if legacy else "seasons", result, path, key, correction["after"][key])
                            if slug in game_spec["direct"] or slug in game_spec["additional"]:
                                put("kvn" if legacy else "seasons", result, path, "passed", True)
                                put("kvn" if legacy else "seasons", result, path, "is_additional", slug in game_spec["additional"])
                            elif result.get("passed") or result.get("is_additional"):
                                raise ProtocolError(f"Неподтверждённый проход или добор {slug}; требуется сверка")
                for field, value in spec.get("stage_updates", {}).items():
                    if field != "additional_notes":
                        raise ProtocolError("Пакет меняет неподдерживаемое поле полуфиналов")
                    put("seasons", stage, stage_path, field, value)
                    put("kvn", raw_stage, raw_path, field, value)
                metadata = spec["import_source"]
                if not metadata.get("after_fingerprint"):
                    raise ProtocolError("Не вычислен fingerprint обновлённого импортного пакета")
                for collection, document, path in (("seasons", season.get("extra") or {}, "extra.import_source"),
                                                   ("kvn", page["season_data"], "season_data.import_source")):
                    imported = document.get("import_source") or {}
                    if imported.get("fingerprint") not in {metadata["before_fingerprint"], metadata["after_fingerprint"], *metadata.get("intermediate_fingerprints", [])}:
                        raise ProtocolError("Изменился импортированный fingerprint; требуется сверка пакета")
                    put(collection, imported, path, "fingerprint", metadata["after_fingerprint"])
                for collection, document, path in (("seasons", season["extra"], "extra"), ("kvn", page["season_data"], "season_data")):
                    corrected_notes = _editorial_notes(document.get("editorial_notes"), spec["editorial_notes"])
                    put(collection, document, path, "editorial_notes", corrected_notes)
            target_ids.update(local_targets)
            for collection, original, fixed in (("seasons", original_season, season), ("kvn", original_page, page)):
                if changes[collection]:
                    sources.append({"collection": collection, "original": original, "fixed": fixed, "changes": changes[collection]})
                    report["source_changes"].append({"collection": collection, "document_id": str(original["_id"]), "changes": changes[collection]})
            expected = {r["_id"]: r for r in build_participations(season, people)}
            existing = {r["_id"]: r for r in rows if str(r.get("season_id")) == str(season["_id"])}
            # Новые игры меняют счётчики ролей, но существующие явные ссылки людей остаются прежними.
            for key, row in expected.items():
                old = existing.get(key)
                if old:
                    expected[key] = {**old, **row}
                    if row["kind"] == "role":
                        expected[key].update({field: old.get(field) for field in ("person_id", "matched_by", "participant_key")})
            upserts = [r for key, r in expected.items() if existing.get(key) != r]
            remove = [r for key, r in existing.items() if key not in expected and r.get("kind") in ("game", "season")]
            if upserts or remove:
                derived.append({"season": season, "upserts": upserts, "remove": remove, "existing": existing})
                report["derived_changes"].append({"season_id": str(season["_id"]), "upsert_ids": [r["_id"] for r in upserts], "remove_ids": [r["_id"] for r in remove]})
        except ProtocolError as exc:
            report["unresolved"].append({"path": spec["path"], "reason": str(exc)})
    report["summary"] = {"source_documents": len(sources), "source_fields": sum(len(s["changes"]) for s in sources),
                          "derived_seasons": len(derived), "derived_upserts": sum(len(d["upserts"]) for d in derived),
                          "derived_removals": sum(len(d["remove"]) for d in derived), "unresolved": len(report["unresolved"])}
    return {"report": report, "sources": sources, "derived": derived, "targets": [teams_by_id[k] for k in sorted(target_ids)]}


async def main(args):
    package = json.loads(args.package.read_text(encoding="utf-8"))
    if getattr(args, "key", None):
        package["seasons"] = [spec for spec in package["seasons"] if spec["key"] == args.key]
        if not package["seasons"]:
            raise ValueError(f"Не найден ключ пакета: {args.key}")
    db, people = None, None
    if args.snapshot_dir:
        if args.apply:
            raise ValueError("BSON-снимок доступен только для dry-run")
        import bson
        def load(collection):
            paths = [args.snapshot_dir / f"{collection}-{suffix}.bson.gz" for suffix in ("final", "after", "before")]
            path = next((p for p in paths if p.exists()), None)
            if path is None:
                raise FileNotFoundError(collection)
            return bson.decode_all(gzip.decompress(path.read_bytes()))
        teams, seasons, pages, rows = [load(c) for c in ("teams", "seasons", "kvn", "participations")]
    else:
        from dotenv import load_dotenv
        from utils.database import get_db
        from services.memberships import load_person_lookup
        load_dotenv()
        db = await get_db()
        teams = await db.teams.find({"show_id": None}).to_list(None)
        seasons = await db.seasons.find({"page_path": {"$in": list(ALLOWED)}}).to_list(None)
        pages = await db.kvn.find({"full_path": {"$in": list(ALLOWED)}}).to_list(None)
        rows = await db.participations.find({"season_id": {"$in": [s["_id"] for s in seasons]}}).to_list(None)
        people = await load_person_lookup(db)
    try:
        plan = build_protocol_plan(package, teams, seasons, pages, rows, people)
        write_report(args.report, plan["report"])
        if args.apply:
            if plan["report"]["unresolved"]:
                raise ValueError("Применение заблокировано: сначала устраните расхождения JSON-отчёта")
            try:
                await apply_lineup_plan(db, plan, args.report)
            finally:
                if plan["report"]["cache_flush_required"]:
                    from services.cache import cache_service
                    try:
                        await cache_service.invalidate_everywhere(db)
                    except Exception as exc:
                        plan["report"]["cache_flush_error"] = str(exc)
                        write_report(args.report, plan["report"])
                        raise
                    plan["report"]["cache_flushed"] = True
                    plan["report"]["cache_flush_required"] = False
                    write_report(args.report, plan["report"])
        print(json.dumps(plan["report"]["summary"], ensure_ascii=False))
        if plan["report"]["cache_flush_required"]:
            print("Требуется общий POST /api/cache/flush (admin).")
    finally:
        if db is not None:
            from utils.database import close_db
            await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--snapshot-dir", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--key", help="Проверить или применить только один сезонный ключ из пакета.")
    asyncio.run(main(parser.parse_args()))
