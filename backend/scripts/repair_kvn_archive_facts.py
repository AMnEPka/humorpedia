#!/usr/bin/env python3
"""Точечная партия подтверждённых дат и идентичности участников архива КВН.

По умолчанию preview; --apply создаёт резервную копию перед записью и сбрасывает
общий кэш. --snapshot-dir позволяет проверить BSON-снимки без подключения к БД.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import gzip
import hashlib
import json
import math
import os
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.repair_kvn_lineups import apply_lineup_plan  # noqa: E402
from scripts.repair_kvn_team_links import write_report  # noqa: E402
from services.competitions import TeamLookup, build_participations, now_iso  # noqa: E402

DEFAULT_PACKAGE = Path(__file__).resolve().parents[1] / "data" / "kvn_archive_facts.json"
IDENTITY_FIELDS = {"name", "slug", "city", "team_id", "legacy_team_id"}
RAW_IDENTITY_FIELDS = {"team_name", "team_slug", "city", "team_id"}
RESULT_FACT_FIELDS = {"place", "total", "scores", "passed", "is_winner", "is_additional"}


class ArchiveFactsError(ValueError):
    pass


def _slot(items, index, description):
    if isinstance(index, bool) or not isinstance(index, int) or index < 0 or index >= len(items):
        raise ArchiveFactsError(f"Не найден ожидаемый {description}")
    return items[index]


def _result_guards(update, lookup, teams_by_id):
    targets = set()
    before, after = update["before"], update["after"]
    for layer, allowed in (("canonical", IDENTITY_FIELDS), ("raw", RAW_IDENTITY_FIELDS)):
        left, right = before[layer], after[layer]
        if not isinstance(left, dict) or not isinstance(right, dict):
            raise ArchiveFactsError("Результат должен быть полным объектом одной строки")
        if {k: v for k, v in left.items() if k not in allowed} != {k: v for k, v in right.items() if k not in allowed}:
            raise ArchiveFactsError("Разрешена только правка идентичности; оценки, места и проходы сохраняются")
    if before == after:
        raise ArchiveFactsError("Пакет не содержит исправления строки")
    target, raw = after["canonical"], after["raw"]
    team_id, slug = target.get("team_id"), target.get("slug")
    team = teams_by_id.get(team_id)
    if (not team or team.get("show_id") or not slug or lookup.by_slug.get(slug) != team_id
            or raw.get("team_slug") != slug or target.get("person_id")
            or raw.get("team_id") not in (None, "", team_id)
            or target.get("legacy_team_id") not in (None, "", team_id)):
        raise ArchiveFactsError("Не подтверждена целевая карточка КВН в исправленной строке")
    targets.add(team_id)
    return targets


def _logical_result(row):
    if row.get("team_id"): return ("team", row["team_id"])
    if row.get("slug"): return ("slug", row["slug"])
    return ("name", row.get("name"), row.get("city"))


def _protocol_guards(update, lookup, teams_by_id):
    before, after = update["before"], update["after"]
    for state in (before, after):
        if any(not isinstance(state[layer], list) or any(not isinstance(row, dict) for row in state[layer]) for layer in ("canonical", "raw")):
            raise ArchiveFactsError("Протокол должен содержать полные массивы объектов canonical/raw")
        if len(state["canonical"]) != len(state["raw"]):
            raise ArchiveFactsError("Число строк копий протокола canonical/raw должно совпадать в before и after")
    if not after["canonical"]:
        raise ArchiveFactsError("Исправленный протокол должен содержать одинаковое непустое число строк canonical/raw")
    if len(after["canonical"]) < len(before["canonical"]):
        raise ArchiveFactsError("Восстановление протокола не может удалять строки; требуется отдельное подтверждённое исправление")
    for layer, allowed in (("canonical", IDENTITY_FIELDS | RESULT_FACT_FIELDS), ("raw", RAW_IDENTITY_FIELDS | RESULT_FACT_FIELDS)):
        for left, right in zip(before[layer], after[layer]):
            if {k: v for k, v in left.items() if k not in allowed} != {k: v for k, v in right.items() if k not in allowed}:
                raise ArchiveFactsError("Полный протокол не может менять дополнительные метаданные существующих строк")
    positions = {}
    for index, row in enumerate(before["canonical"]): positions.setdefault(_logical_result(row), set()).add(index)
    for index, row in enumerate(after["canonical"]):
        if _logical_result(row) in positions and index not in positions[_logical_result(row)]:
            raise ArchiveFactsError("Перестановка существующих участников запрещена: сохраните физические позиции и добавьте новую строку в конец")
    targets = set()
    for target, raw in zip(after["canonical"], after["raw"]):
        team_id, slug = target.get("team_id"), target.get("slug") or ""
        if target.get("person_id") or raw.get("team_slug", "") != slug or not target.get("name") or not raw.get("team_name"):
            raise ArchiveFactsError("Идентичность команды canonical/raw в протоколе не согласована")
        if target["name"] != raw["team_name"] or target.get("city", "") != raw.get("city", ""):
            raise ArchiveFactsError("Имя и город команды after должны совпадать в canonical/raw")
        if team_id:
            team = teams_by_id.get(team_id)
            if (not team or team.get("show_id") or not slug or lookup.by_slug.get(slug) != team_id
                    or raw.get("team_id") not in (None, "", team_id) or target.get("legacy_team_id") not in (None, "", team_id)):
                raise ArchiveFactsError("Не подтверждена ссылка команды полного протокола")
            if team_id in targets:
                raise ArchiveFactsError("Целевой team_id повторяется в исправленном протоколе")
            targets.add(team_id)
        elif lookup.by_slug.get(slug) or raw.get("team_id") or target.get("legacy_team_id"):
            raise ArchiveFactsError("Полный протокол не может удалять подтверждённую связь команды")
        for row in (target, raw):
            place = row.get("place")
            if place is not None and (isinstance(place, bool) or not isinstance(place, (int, float)) or not math.isfinite(place) or place < 1 or int(place) != place):
                raise ArchiveFactsError("Место должно быть положительным целым числом или null")
            scores = row.get("scores") or {}
            if not isinstance(scores, dict) or any(not isinstance(key, str) or not key.strip() for key in scores):
                raise ArchiveFactsError("Оценки должны быть словарём названий конкурсов")
            for value in [row.get("total"), *scores.values()]:
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)):
                    raise ArchiveFactsError("Итог и оценки должны быть конечными числами или null")
            if any(not isinstance(row.get(field, False), bool) for field in ("passed", "is_winner", "is_additional")):
                raise ArchiveFactsError("Отметки прохода и победы должны быть логическими значениями")
        for field in RESULT_FACT_FIELDS:
            default = {} if field == "scores" else False if field in ("passed", "is_winner", "is_additional") else None
            if target.get(field, default) != raw.get(field, default):
                raise ArchiveFactsError(f"Подтверждённое поле {field} отличается в canonical/raw")
    return targets


def _contests_guards(update):
    for state in ("before", "after"):
        for layer in ("canonical", "raw"):
            value = update[state][layer]
            if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value) or len(set(value)) != len(value):
                raise ArchiveFactsError("Конкурсы должны быть списком уникальных непустых названий")
    if update["after"]["canonical"] != update["after"]["raw"]:
        raise ArchiveFactsError("Списки конкурсов canonical/raw не совпали")


def _roster_references(spec, fixed, baseline, page, changes, lookup, teams_by_id):
    targets, seen = set(), set()
    for update in spec.get("updates") or []:
        index = update["row_index"]
        if update.get("field") != "roster_reference" or index in seen or not (update.get("sources") or spec.get("sources")):
            raise ArchiveFactsError("Нужна неповторяющаяся roster_reference с подтверждающим источником")
        seen.add(index)
        merged = {}
        for layer, collection, refs, prefix, allowed in (
            ("canonical", "seasons", fixed.get("teams") or [], "teams", {"team_id", "slug", "name", "city"}),
            ("raw", "kvn", (page.get("season_data") or {}).get("all_teams") or [], "season_data.all_teams", {"team_id", "slug", "name", "city"}),
        ):
            row = _slot(refs, index, "сезонная строка")
            before, after = update["before"][layer], update["after"][layer]
            required = {"slug", "team_id"} if layer == "canonical" else {"slug"}
            if (not isinstance(row, dict) or not isinstance(before, dict) or not isinstance(after, dict)
                    or set(before) != set(after) or not required.issubset(before) or not set(before).issubset(allowed)
                    or not set(before).issubset(row)):
                raise ArchiveFactsError("roster_reference должна задавать существующее подмножество полей идентичности")
            actual = {key: row[key] for key in before}
            if actual != before and actual != after:
                raise ArchiveFactsError("Изменилось ожидаемое подмножество сезонной строки")
            if layer == "canonical": baseline["teams"][index].update(copy.deepcopy(before))
            merged[layer] = {**row, **after}
            for field, value in after.items():
                if row[field] != value:
                    changes[collection].append({"field": f"{prefix}.{index}.{field}", "before": copy.deepcopy(row[field]), "after": copy.deepcopy(value), "existed_before": True, "rule": spec["key"]})
                    row[field] = copy.deepcopy(value)
        target, raw = merged["canonical"], merged["raw"]
        team_id, slug = target.get("team_id"), target.get("slug")
        team = teams_by_id.get(team_id)
        if not team or team.get("show_id") or lookup.by_slug.get(slug) != team_id or raw.get("slug") != slug or raw.get("team_id") not in (None, "", team_id):
            raise ArchiveFactsError("Не подтверждена целевая ссылка сезонной строки")
        targets.add(team_id)
    return targets


def _roster_city(spec, fixed, baseline, page, changes, lookup, teams_by_id):
    rule = spec.get("roster_city")
    if not rule:
        return set()
    if any(not isinstance(rule.get(key), str) or not rule[key].strip() for key in ("slug", "team_id", "before", "after")) or rule["before"] == rule["after"]:
        raise ArchiveFactsError("Для города нужны разные непустые строковые before/after и точная команда")
    team = teams_by_id.get(rule["team_id"])
    if not rule.get("sources") or not team or team.get("show_id") or lookup.by_slug.get(rule["slug"]) != rule["team_id"]:
        raise ArchiveFactsError("Не подтверждён город сезонного участника или его карточка")
    for collection, refs, prefix in (("seasons", fixed.get("teams") or [], "teams"),
                                       ("kvn", (page.get("season_data") or {}).get("all_teams") or [], "season_data.all_teams")):
        matches = [(i, ref) for i, ref in enumerate(refs) if isinstance(ref, dict) and ref.get("slug") == rule["slug"]]
        if len(matches) != 1:
            raise ArchiveFactsError("Сезонный участник не найден однозначно по slug")
        index, ref = matches[0]
        if ref.get("team_id") not in ((rule["team_id"],) if collection == "seasons" else (None, "", rule["team_id"])):
            raise ArchiveFactsError("У сезонного участника другая ссылка на команду")
        if "city" not in ref or ref["city"] not in (rule["before"], rule["after"]):
            raise ArchiveFactsError("Изменился ожидаемый город сезонного участника")
        if collection == "seasons": baseline["teams"][index]["city"] = rule["before"]
        if ref["city"] != rule["after"]:
            changes[collection].append({"field": f"{prefix}.{index}.city", "before": ref["city"], "after": rule["after"], "existed_before": True, "rule": spec["key"]})
            ref["city"] = rule["after"]
    return {rule["team_id"]}


def _derived_plan(before, after, rows, game_ids):
    before_rows, after_rows = build_participations(before), build_participations(after)
    expected_before = {r["_id"]: r for r in before_rows}
    expected_after = {r["_id"]: r for r in after_rows}
    if len(expected_before) != len(before_rows) or len(expected_after) != len(after_rows):
        raise ArchiveFactsError("Повторяются сформированные ID строк участия")
    season_rows = [r for r in rows if str(r.get("season_id")) == str(after["_id"])]
    existing = {r["_id"]: r for r in season_rows}
    if len(existing) != len(season_rows):
        raise ArchiveFactsError("Повторяются ID строк участия")
    for row in season_rows:
        if row.get("kind") == "game" and row.get("game_id") in game_ids and row["_id"] not in expected_before and row["_id"] not in expected_after:
            raise ArchiveFactsError("В целевой игре найдена посторонняя производная строка")
    impacted = {key for key in expected_before.keys() | expected_after.keys() if expected_before.get(key) != expected_after.get(key)}
    upserts, remove = [], []
    for key in sorted(impacted):
        old, fresh = existing.get(key), expected_after.get(key)
        candidates = [r for r in (expected_before.get(key), fresh) if r is not None]
        if old is not None:
            for field in set().union(*(r.keys() for r in candidates)):
                if not any(old.get(field) == candidate.get(field) for candidate in candidates):
                    raise ArchiveFactsError(f"Производная строка {key}: изменилось неподтверждённое поле {field}")
        if fresh is None:
            if old is not None: remove.append(old)
        else:
            merged = {**copy.deepcopy(old or {}), **fresh}
            if old != merged: upserts.append(merged)
    return {"season": after, "upserts": upserts, "remove": remove, "existing": existing} if upserts or remove else None


def build_repair_plan(package, teams, seasons, pages, rows):
    if package.get("version") != 1 or not isinstance(package.get("seasons"), list):
        raise ValueError("Неподдерживаемый пакет архивных фактов")
    specs = package["seasons"]
    if len({s["season_id"] for s in specs}) != len(specs) or len({s["page_id"] for s in specs}) != len(specs):
        raise ValueError("Один сезон или страница повторяются в пакете")
    report = {"version": 1, "repair": "kvn_archive_facts", "created_at": now_iso(), "mode": "dry_run", "status": "planned",
              "package_sha256": hashlib.sha256(json.dumps(package, ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
              "source_changes": [], "derived_changes": [], "unresolved": [], "applied": [], "cache_flush_required": False}
    season_by_id = {str(s["_id"]): s for s in seasons}
    page_by_id = {str(p["_id"]): p for p in pages}
    teams_by_id, lookup = {str(t["_id"]): t for t in teams}, TeamLookup(teams)
    sources, derived, targets = [], [], set()
    for spec in specs:
        try:
            original = season_by_id.get(spec["season_id"])
            original_page = page_by_id.get(spec["page_id"])
            if (not original or not original_page or not spec["path"].startswith("kvn/")
                    or original.get("show") != "kvn" or original.get("page_collection") != "kvn"
                    or str(original.get("page_id")) != spec["page_id"]
                    or original.get("page_path", "").strip("/") != spec["path"]
                    or original_page.get("full_path", "").strip("/") != spec["path"]):
                raise ArchiveFactsError("Изменились страница КВН, сезон или их связь")
            fixed, baseline, page = copy.deepcopy(original), copy.deepcopy(original), copy.deepcopy(original_page)
            changes = {"seasons": [], "kvn": []}
            seen_games, target_games = set(), set()
            for game_spec in spec["games"]:
                if not game_spec.get("sources"):
                    raise ArchiveFactsError("Исправление игры не содержит подтверждающих источников")
                si, gi = game_spec["stage_index"], game_spec["game_index"]
                if (si, gi) in seen_games:
                    raise ArchiveFactsError("Игра повторяется в пакете")
                seen_games.add((si, gi))
                stage = _slot(fixed.get("stages") or [], si, "этап canonical")
                raw_stage = _slot((page.get("season_data") or {}).get("stages") or [], si, "этап raw")
                if stage.get("id") != game_spec["stage_id"] or any(s.get("name") != game_spec["stage_name"] for s in (stage, raw_stage)):
                    raise ArchiveFactsError("Изменились ID, имя или порядок этапа")
                game, raw = _slot(stage.get("games") or [], gi, "игра canonical"), _slot(raw_stage.get("games") or [], gi, "игра raw")
                if (game.get("id") != game_spec["game_id"] or raw.get("id") != game_spec["raw_game_id"]
                        or any(g.get("name") != game_spec["game_name"] for g in (game, raw))):
                    raise ArchiveFactsError("Изменились ID, имя или порядок игры")
                target_games.add(game["id"])
                seen_fields = set()
                if any(u.get("field") == "protocol_results" for u in game_spec["updates"]) and any(u.get("field") == "results" for u in game_spec["updates"]):
                    raise ArchiveFactsError("В одной игре нельзя смешивать results и protocol_results")
                for update in game_spec["updates"]:
                    field = update["field"]
                    update_key = (field, game_spec["game_id"], update.get("row_index"))
                    if field not in ("date", "notes", "results", "protocol_results", "contests") or update_key in seen_fields:
                        raise ArchiveFactsError("Допустимы только неповторяющиеся date, notes, contests, results и protocol_results")
                    if field != "results" and "row_index" in update:
                        raise ArchiveFactsError("row_index допустим только для results")
                    seen_fields.add(update_key)
                    if any(set(update[state]) != {"canonical", "raw"} for state in ("before", "after")):
                        raise ArchiveFactsError("Требуются точные значения before/after для canonical и raw")
                    if field == "date":
                        after_date = update["after"]["canonical"]
                        if not isinstance(after_date, str) or update["after"]["raw"] != after_date or date.fromisoformat(after_date).isoformat() != after_date:
                            raise ArchiveFactsError("Подтверждённая дата должна быть одинаковой и иметь формат YYYY-MM-DD")
                    elif field == "notes":
                        note = update["after"]["canonical"]
                        if not isinstance(note, str) or not note.strip() or update["after"]["raw"] != note:
                            raise ArchiveFactsError("Подтверждённое примечание должно совпадать в обеих версиях")
                    elif field == "results":
                        targets.update(_result_guards(update, lookup, teams_by_id))
                    elif field == "protocol_results":
                        targets.update(_protocol_guards(update, lookup, teams_by_id))
                    else:
                        _contests_guards(update)
                    for layer, collection, document, prefix in (("canonical", "seasons", game, f"stages.{si}.games.{gi}"),
                                                                  ("raw", "kvn", raw, f"season_data.stages.{si}.games.{gi}")):
                        actual_field = ("teams" if layer == "raw" else "results") if field in ("results", "protocol_results") else field
                        if actual_field not in document:
                            raise ArchiveFactsError(f"Отсутствует исходное поле {layer}/{actual_field}")
                        before, after = update["before"][layer], update["after"][layer]
                        index = update.get("row_index")
                        current = _slot(document.get(actual_field) or [], index, "строка результата") if field == "results" else document.get(actual_field)
                        if current != before and current != after:
                            raise ArchiveFactsError(f"Изменилось ожидаемое {layer}/{prefix}.{actual_field}")
                        if current != after:
                            if field == "results": document[actual_field][index] = copy.deepcopy(after)
                            else: document[actual_field] = copy.deepcopy(after)
                            changes[collection].append({"field": f"{prefix}.{actual_field}" + (f".{index}" if field == "results" else ""), "before": copy.deepcopy(current),
                                                        "after": copy.deepcopy(after), "existed_before": True, "rule": spec["key"]})
                    if field == "results": baseline["stages"][si]["games"][gi][field][update["row_index"]] = copy.deepcopy(update["before"]["canonical"])
                    else: baseline["stages"][si]["games"][gi]["results" if field == "protocol_results" else field] = copy.deepcopy(update["before"]["canonical"])
                if any(u.get("field") in ("contests", "protocol_results") for u in game_spec["updates"]):
                    contests = game.get("contests") or []
                    if contests != (raw.get("contests") or []):
                        raise ArchiveFactsError("Итоговые конкурсы canonical/raw не совпали")
                    if any(set(row.get("scores") or {}) - set(contests) for row in game.get("results") or []):
                        raise ArchiveFactsError("Оценка относится к конкурсу, отсутствующему в протоколе")
            targets.update(_roster_city(spec, fixed, baseline, page, changes, lookup, teams_by_id))
            targets.update(_roster_references(spec, fixed, baseline, page, changes, lookup, teams_by_id))
            local_sources = []
            for collection, old, new in (("seasons", original, fixed), ("kvn", original_page, page)):
                if changes[collection]:
                    timestamp = now_iso()
                    new["updated_at"] = timestamp
                    changes[collection].append({"field": "updated_at", "before": old.get("updated_at"), "after": timestamp,
                                                "existed_before": "updated_at" in old, "rule": spec["key"]})
                    local_sources.append({"collection": collection, "original": old, "fixed": new, "changes": changes[collection]})
            local_derived = _derived_plan(baseline, fixed, rows, target_games)
            sources.extend(local_sources)
            if local_derived: derived.append(local_derived)
        except (ArchiveFactsError, KeyError, TypeError, IndexError, ValueError) as exc:
            report["unresolved"].append({"key": spec.get("key"), "path": spec.get("path"), "reason": str(exc)})
    if report["unresolved"]:
        sources, derived, targets = [], [], set()
        report["status"] = "blocked"
    report["source_changes"] = [{"collection": s["collection"], "document_id": str(s["original"]["_id"]), "changes": s["changes"]} for s in sources]
    report["derived_changes"] = [{"season_id": str(d["season"]["_id"]), "upsert_ids": [r["_id"] for r in d["upserts"]], "remove_ids": [r["_id"] for r in d["remove"]]} for d in derived]
    report["summary"] = {"source_documents": len(sources), "source_fields": sum(len(s["changes"]) for s in sources),
                          "derived_upserts": sum(len(d["upserts"]) for d in derived), "derived_removals": sum(len(d["remove"]) for d in derived),
                          "unresolved": len(report["unresolved"])}
    affected = {s["season_id"] for s in specs}
    snapshot = {"seasons": [s for s in seasons if str(s["_id"]) in affected],
                "kvn": [p for p in pages if str(p["_id"]) in {s["page_id"] for s in specs}],
                "participations": [r for r in rows if str(r.get("season_id")) in affected],
                "teams": [teams_by_id[k] for k in sorted(targets)]}
    return {"report": report, "sources": sources, "derived": derived,
            "targets": snapshot["teams"], "snapshot": snapshot}


async def apply_archive_plan(db, plan, report_path, backup_dir=None):
    report = plan["report"]
    if report["unresolved"]:
        raise ArchiveFactsError("Применение запрещено: сначала устраните расхождения отчёта")
    if plan["sources"] or plan["derived"]:
        from bson import json_util
        directory = Path(backup_dir or report_path.parent)
        directory.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = directory / f"kvn-archive-facts-before-{timestamp}-{uuid.uuid4().hex[:8]}.json"
        with backup.open("x", encoding="utf-8") as stream:
            stream.write(json_util.dumps({"version": 1, "created_at": now_iso(), "package_sha256": report["package_sha256"],
                                          "collections": plan["snapshot"]}, ensure_ascii=False, indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        report["backup_path"] = str(backup)
        write_report(report_path, report)
    try:
        await apply_lineup_plan(db, plan, report_path)
    finally:
        if report["cache_flush_required"]:
            from services.cache import cache_service
            try:
                await cache_service.invalidate_everywhere(db)
            except Exception as exc:
                report["cache_flush_error"] = str(exc)
                write_report(report_path, report)
                raise
            report.update(cache_flush_required=False, cache_flushed=True)
            write_report(report_path, report)


async def main(args):
    package = json.loads(args.package.read_text(encoding="utf-8"))
    db = None
    if args.snapshot_dir:
        if args.apply: raise ValueError("BSON-снимок доступен только для preview")
        import bson
        def load(collection):
            path = next((args.snapshot_dir / f"{collection}-{suffix}.bson.gz" for suffix in ("final", "after", "before")
                         if (args.snapshot_dir / f"{collection}-{suffix}.bson.gz").exists()), None)
            if path is None: raise FileNotFoundError(collection)
            return bson.decode_all(gzip.decompress(path.read_bytes()))
        teams, seasons, pages, rows = [load(c) for c in ("teams", "seasons", "kvn", "participations")]
    else:
        from dotenv import load_dotenv
        from utils.database import get_db
        load_dotenv()
        db = await get_db()
        season_ids = [s["season_id"] for s in package["seasons"]]
        teams = await db.teams.find({"show_id": None}).to_list(None)
        seasons = await db.seasons.find({"_id": {"$in": season_ids}}).to_list(None)
        # A season can store its page's BSON ObjectId as a string. The plan
        # verifies the actual document ID and its path after loading it.
        pages = await db.kvn.find({"full_path": {"$in": [s["path"] for s in package["seasons"]]}}).to_list(None)
        rows = await db.participations.find({"season_id": {"$in": season_ids}}).to_list(None)
    try:
        plan = build_repair_plan(package, teams, seasons, pages, rows)
        if args.report.exists():
            previous = json.loads(args.report.read_text(encoding="utf-8"))
            if previous.get("repair") == plan["report"]["repair"] and previous.get("package_sha256") == plan["report"]["package_sha256"]:
                if previous.get("cache_flush_required"):
                    plan["report"].update(cache_flush_required=True, resumed_cache_flush=True)
                prior_backup = previous.get("backup_path") or previous.get("previous_backup_path")
                if prior_backup: plan["report"]["previous_backup_path"] = prior_backup
        write_report(args.report, plan["report"])
        if args.apply: await apply_archive_plan(db, plan, args.report, args.backup_dir)
        print(json.dumps(plan["report"]["summary"], ensure_ascii=False))
        print(f"Отчёт: {args.report}")
    finally:
        if db is not None:
            from utils.database import close_db
            await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--snapshot-dir", type=Path)
    parser.add_argument("--backup-dir", type=Path)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args()))
