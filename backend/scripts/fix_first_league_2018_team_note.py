"""Correct one false team equivalence in 1L-2018, including its public mirrors.

Dry-run is the default. --apply requires a new --backup file; only the exact
statement is changed. IDs, source text, updated_at and an absent season claim
guard the writes. Existing game data and module structure are left intact.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import html
from pathlib import Path
import re
import sys

from bson import json_util

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PAGE_ID = "66b20854-f7c0-4f0c-966a-a400bb24fd98"
SEASON_ID = "aec361ca-4c51-56d2-baca-ec629ec7e039"
DATABASE = "humorpedia_unified"
OLD_TEXT = ('Команда «Голливуд» из Воронежа выступала под названием «Сборная ВГАУ». '
            'Чтобы избежать путаницы с другой сборной ВГАУ, будем называть её «Голливуд».')
NEW_TEXT = ('В заявке сезона «Голливуд» и Сборная ВГАУ указаны отдельно. '
            '<a href="https://kvn.ru/journal/14916">Состав Первой лиги КВН 2018 года</a>.')


def strings_in(value, path=""):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from strings_in(child, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from strings_in(child, f"{path}.{index}")
    elif isinstance(value, str):
        yield path, value


def plan_note_fix(documents):
    page, season = documents.get("kvn"), documents.get("seasons")
    if not page or not season or page.get("_id") != PAGE_ID or season.get("_id") != SEASON_ID:
        raise ValueError("Не найдена ожидаемая пара документов 1l-2018")
    if (page.get("slug") != "1l-2018" or season.get("slug") != "1l-2018"
            or page.get("full_path") != "kvn/1l-kvn/1l-2018" or season.get("page_id") != PAGE_ID):
        raise ValueError("Документы не соответствуют 1l-2018")
    if season.get("_write_claim"):
        raise ValueError("Сезон сейчас изменяется другим writer")
    changes = []
    for collection in ("seasons", "kvn"):
        for field, before in strings_in(documents[collection]):
            if OLD_TEXT in before:
                changes.append({"collection": collection, "_id": documents[collection]["_id"],
                                "field": field, "before": before, "after": before.replace(OLD_TEXT, NEW_TEXT)})
            else:
                text = html.unescape(re.sub(r"<[^>]*>", "", before))
                if ("Голливуд" in text and "Сборная ВГАУ" in text
                        and ("выступала под названием" in text or "будем называть" in text)):
                    raise ValueError(f"Обнаружен неожиданный вариант ложного утверждения: {collection}.{field}")
    return changes


def write_json(path, value, *, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x" if exclusive else "w", encoding="utf-8") as output:
        output.write(json_util.dumps(value, ensure_ascii=False, indent=2) + "\n")


def guard_for(document, changes, collection):
    guard = {"_id": document["_id"], "updated_at": document.get("updated_at"),
             **{row["field"]: row["before"] for row in changes}}
    if collection == "seasons":
        guard["_write_claim"] = {"$exists": False}
    return guard


async def main(args):
    if args.apply and not args.backup:
        raise ValueError("Для --apply обязателен --backup")
    if args.backup and args.backup.resolve() == args.report.resolve():
        raise ValueError("Резервная копия и отчёт должны быть разными файлами")
    from dotenv import load_dotenv
    from utils.database import close_db, get_db
    load_dotenv()
    db = await get_db()
    try:
        expected_db = getattr(args, "expected_db", DATABASE)
        if db.name != expected_db:
            raise ValueError(f"Подключена БД {db.name}, ожидалась {expected_db}")
        documents = {
            "seasons": await db.seasons.find_one({"_id": SEASON_ID}),
            "kvn": await db.kvn.find_one({"_id": PAGE_ID}),
        }
        changes = plan_note_fix(documents)
        report = {"mode": "dry-run", "database": db.name, "changes": changes, "applied": [],
                  "fields_changed": len(changes)}
        write_json(args.report, report)
        if args.apply and changes:
            # Recheck both records before creating the backup and the first write.
            grouped = {name: [row for row in changes if row["collection"] == name] for name in documents}
            for name, rows in grouped.items():
                if rows and not await db[name].find_one(guard_for(documents[name], rows, name)):
                    raise RuntimeError(f"Документ изменён после чтения: {name}")
            write_json(args.backup, {"database": db.name, "created_at": datetime.now(timezone.utc),
                                     "documents": documents}, exclusive=True)
            report.update(mode="applying", backup=str(args.backup))
            write_json(args.report, report)
            try:
                for name, rows in grouped.items():
                    if not rows:
                        continue
                    result = await db[name].update_one(guard_for(documents[name], rows, name),
                        {"$set": {row["field"]: row["after"] for row in rows}})
                    if result.matched_count != 1:
                        raise RuntimeError(f"CAS не совпал: {name}; применённые поля указаны в отчёте")
                    report["applied"].extend({"collection": name, "field": row["field"]} for row in rows)
                    write_json(args.report, report)
                current = {"seasons": await db.seasons.find_one({"_id": SEASON_ID}),
                           "kvn": await db.kvn.find_one({"_id": PAGE_ID})}
                remaining = plan_note_fix(current)
                if remaining:
                    raise RuntimeError("После применения остались неисправленные поля")
                report.update(mode="applied", remaining_fields=0)
                write_json(args.report, report)
            except Exception as exc:
                report.update(mode="interrupted", error=str(exc))
                write_json(args.report, report)
                raise
            finally:
                from services.cache import cache_service
                await cache_service.invalidate_everywhere(db)
        elif args.apply:
            # Replay may follow a process interruption after the final content
            # write but before invalidation. No content write or new backup.
            from services.cache import cache_service
            await cache_service.invalidate_everywhere(db)
            report.update(mode="applied", remaining_fields=0)
            write_json(args.report, report)
        print(json_util.dumps({key: report[key] for key in ("mode", "fields_changed", "applied")}, ensure_ascii=False))
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--expected-db", default=DATABASE, help="Проверить имя БД, выбранной окружением")
    asyncio.run(main(parser.parse_args()))
