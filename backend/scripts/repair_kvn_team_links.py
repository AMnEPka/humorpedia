#!/usr/bin/env python3
"""Исправить только подтверждённые именем/алиасом и slug ссылки на команды КВН.

По умолчанию только JSON-отчёт. Запись: --apply --report /app/.../repair.json.
После записи требуется общий POST /api/cache/flush (admin).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.competitions import (  # noqa: E402
    TeamLookup, build_participations, load_team_lookup, now_iso, plan_kvn_team_link_repairs,
)
from scripts.repair_kvn_team_names import confirmed_spellings, load_decisions


def build_repair_plan(lookup: TeamLookup, seasons: list, pages: list, rows: list,
                      *, rebuild_season_ids: tuple = ()) -> dict:
    """План без записи: источники правятся по полям, производные — только затронутых сезонов."""
    report = {"version": 1, "created_at": now_iso(), "mode": "dry_run", "status": "planned",
              "source_changes": [], "unresolved": [], "derived_changes": [],
              "applied": [], "cache_flush_required": False}
    sources, derived, affected = [], [], set(rebuild_season_ids)
    fixed_seasons = {str(s["_id"]): s for s in seasons}
    by_page = {str(s.get("page_id")): str(s["_id"]) for s in seasons if s.get("page_collection") == "kvn"}
    hidden_legacy = 0
    approved = confirmed_spellings(load_decisions())
    confirmed_count = 0
    for collection, documents, legacy in (("seasons", seasons, False), ("kvn", pages, True)):
        for document in documents:
            fixed, changes, issues = plan_kvn_team_link_repairs(document, lookup, legacy=legacy)
            context = {"collection": collection, "document_id": str(document["_id"])}
            path = (document.get("full_path") if legacy else document.get("page_path")) or ""
            for issue in issues:
                ids = set((issue.get("ids") or {}).values())
                if (issue.get("conflict_type") == "aligned_id_name_unconfirmed" and len(ids) == 1
                        and issue["slug_candidates"] == [str(next(iter(ids)))]
                        and (path.strip("/"), issue["slug"], str(next(iter(ids))), issue["name"]) in approved):
                    confirmed_count += 1
                else:
                    report["unresolved"].append({**context, **issue})
            if not changes:
                continue
            report["source_changes"].append({**context, "changes": changes})
            sources.append({"collection": collection, "original": document, "fixed": fixed, "changes": changes})
            if legacy:
                season_id = by_page.get(str(document["_id"]))
                if season_id:
                    affected.add(season_id)
                else:
                    report["unresolved"].append({**context, "reason": "missing_season"})
            else:
                fixed_seasons[str(document["_id"])] = fixed
                affected.add(str(document["_id"]))
                hidden_legacy += sum(c["field"].endswith("legacy_team_id") and
                                     _value_at(document, c["field"].rsplit(".", 1)[0] + ".team_id") == c["after"]
                                     for c in changes)

    visible_discrepancies = 0
    for row in rows:
        if row.get("kind") not in ("season", "game") or not row.get("team_id"):
            continue
        evidence = lookup.link_evidence(row.get("slug"), row.get("name"))
        # Тот же критерий, что в исходном отчёте: оба ID существуют и различаются.
        mismatch = (str(row["team_id"]) in lookup.ids and len(evidence["slug_candidates"]) == 1
                    and str(row["team_id"]) not in evidence["slug_candidates"])
        visible_discrepancies += int(bool(mismatch and row.get("kind") == "game"))
        if not mismatch:
            continue
        if evidence["target_id"] and str(row.get("season_id")) in fixed_seasons:
            affected.add(str(row["season_id"]))
        else:
            report["unresolved"].append({"collection": "participations", "document_id": str(row["_id"]),
                                         "season_id": row.get("season_id"), "slug": row.get("slug"),
                                         "name": row.get("name"), "team_id": row.get("team_id"),
                                         "conflict_type": "id_slug_conflict", **evidence})

    for season_id in sorted(affected):
        if season_id not in fixed_seasons:
            report["unresolved"].append({"collection": "seasons", "document_id": season_id,
                                         "reason": "missing_season_on_resume"})
            continue
        season = fixed_seasons[season_id]
        # Роли людей и любые другие виды строк не относятся к этой правке.
        expected = {r["_id"]: r for r in build_participations(season) if r["kind"] in ("season", "game")}
        existing = {r["_id"]: r for r in rows if str(r.get("season_id")) == season_id
                    and r.get("kind") in ("season", "game")}
        upserts = [row for key, row in expected.items() if existing.get(key) != row]
        remove = [row for key, row in existing.items() if key not in expected]
        if upserts or remove:
            derived.append({"season": season, "upserts": upserts, "remove": remove, "existing": existing})
            report["derived_changes"].append({"season_id": season_id,
                "upsert_ids": [r["_id"] for r in upserts], "remove_ids": [r["_id"] for r in remove]})

    report["summary"] = {
        "scanned_seasons": len(seasons), "scanned_pages": len(pages),
        "editor_confirmed_name_refs": confirmed_count,
        "visible_game_discrepancies": visible_discrepancies,
        "source_documents": len(sources), "source_id_fields": sum(len(s["changes"]) for s in sources),
        "hidden_legacy_id_fields": hidden_legacy, "derived_seasons": len(derived),
        "derived_upserts": sum(len(d["upserts"]) for d in derived),
        "derived_removals": sum(len(d["remove"]) for d in derived), "unresolved": len(report["unresolved"]),
        "unresolved_id_slug_conflicts": sum(r.get("conflict_type") == "id_slug_conflict" for r in report["unresolved"]),
        "aligned_id_unconfirmed_names": sum(r.get("conflict_type") == "aligned_id_name_unconfirmed" for r in report["unresolved"]),
    }
    report["affected_team_ids"] = sorted({str(c[key]) for source in sources for c in source["changes"]
                                          for key in ("before", "after")} |
                                         {str(r["team_id"]) for d in derived for r in d["upserts"] + d["remove"]
                                          if r.get("team_id")})
    return {"report": report, "sources": sources, "derived": derived}


def _value_at(document: dict, path: str):
    value = document
    for part in path.split("."):
        if isinstance(value, list):
            value = value[int(part)]
        elif isinstance(value, dict):
            value = value.get(part)
        else:
            return None
    return value


def write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=f".{path.name}.", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


async def apply_repair_plan(db, plan: dict, report_path: Path) -> None:
    """CAS защищает источники; сначала пишутся новые строки, затем удаляются устаревшие."""
    report = plan["report"]
    report.update(mode="apply", status="applying")
    write_report(report_path, report)
    try:
        for source in plan["sources"]:
            original, changes = source["original"], source["changes"]
            query = {"_id": original["_id"]}
            if source["collection"] == "kvn":
                query["season_data"] = original.get("season_data")
            else:
                query.update({key: original.get(key) for key in ("teams", "winners", "stages")})
                if "updated_at" in original:
                    query["updated_at"] = original["updated_at"]
            result = await db[source["collection"]].update_one(query, {"$set": {c["field"]: c["after"] for c in changes}})
            if result.matched_count != 1:
                raise RuntimeError(f"Документ изменился после проверки: {source['collection']}/{original['_id']}")
            report["applied"].append({"collection": source["collection"], "document_id": str(original["_id"])})
            report["cache_flush_required"] = True
            write_report(report_path, report)
        for item in plan["derived"]:
            season = item["season"]
            if await db.seasons.find_one({"_id": season["_id"]}) != season:
                raise RuntimeError(f"Сезон изменился после проверки: {season['_id']}")
            for row in item["upserts"]:
                old = item["existing"].get(row["_id"])
                if old is None:
                    # DuplicateKeyError останавливает проход, сохраняя свежую конкурентную вставку.
                    await db.participations.insert_one(row)
                else:
                    result = await db.participations.replace_one(old, row, upsert=False)
                    if result.matched_count != 1:
                        raise RuntimeError(f"Строка участия изменилась после проверки: {row['_id']}")
                report["cache_flush_required"] = True
            for row in item["remove"]:
                result = await db.participations.delete_one(row)
                if result.deleted_count != 1:
                    raise RuntimeError(f"Строка участия изменилась после проверки: {row['_id']}")
                report["cache_flush_required"] = True
            report["applied"].append({"collection": "participations", "season_id": str(season["_id"])})
            write_report(report_path, report)
        report["status"] = "complete"
    except Exception as exc:
        report.update(status="interrupted", error=str(exc))
        raise
    finally:
        write_report(report_path, report)


async def main(args) -> None:
    from dotenv import load_dotenv
    from utils.database import close_db, get_db

    load_dotenv()
    db = await get_db()
    try:
        lookup = await load_team_lookup(db)
        seasons = await db.seasons.find({"show": "kvn"}).to_list(None)
        pages = await db.kvn.find({"season_data": {"$exists": True}}).to_list(None)
        rows = await db.participations.find({"show": "kvn", "kind": {"$in": ["game", "season"]}}).to_list(None)
        previous = json.loads(args.report.read_text(encoding="utf-8")) if args.report.exists() else {}
        resume = ()
        if previous.get("version") == 1:
            if previous.get("status") in ("applying", "interrupted"):
                resume = tuple(item["season_id"] for item in previous.get("derived_changes", []))
            elif previous.get("status") == "planned":
                resume = tuple(previous.get("resumed_season_ids", []))
        plan = build_repair_plan(lookup, seasons, pages, rows, rebuild_season_ids=resume)
        if resume:
            # Сохраняем доказательства частичного применения перед новым проходом.
            write_report(args.report.with_name(args.report.stem + ".previous.json"), previous)
            plan["report"]["resumed_season_ids"] = list(resume)
        write_report(args.report, plan["report"])
        if args.apply:
            await apply_repair_plan(db, plan, args.report)
        print(json.dumps(plan["report"]["summary"], ensure_ascii=False))
        print(f"Отчёт: {args.report}")
        if plan["report"]["cache_flush_required"]:
            print("Требуется общий POST /api/cache/flush (admin).")
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Записать подтверждённые исправления")
    parser.add_argument("--report", required=True, type=Path, help="Путь к JSON-отчёту")
    asyncio.run(main(parser.parse_args()))
