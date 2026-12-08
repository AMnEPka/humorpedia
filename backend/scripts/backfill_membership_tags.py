"""Backfill confirmed roster tags. Dry-run by default; --apply requires a new backup file.

  python scripts/backfill_membership_tags.py --report /app/backups/membership-tags-dry-run.json
  python scripts/backfill_membership_tags.py --apply --backup /app/backups/membership-tags-before.json --report /app/backups/membership-tags-apply.json

The backup contains the exact source snapshot (teams, memberships and people).
Previously editorial tags retain their ownership. Candidate/name-only and rejected
links never create tags. An offline --snapshot accepts a previous backup, read-only.
"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import sys

from bson import json_util

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from services.membership_tags import plan_membership_tags, sync_membership_tags

DEFAULT_DATABASE = "humorpedia_unified"


def write_json(path, value, *, exclusive=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x" if exclusive else "w", encoding="utf-8") as output:
        output.write(json_util.dumps(value, ensure_ascii=False, indent=2) + "\n")


async def main(args):
    if args.snapshot and args.report.resolve() == args.snapshot.resolve():
        raise ValueError("Снимок и отчёт должны быть разными файлами")
    if args.apply:
        if not args.backup:
            raise ValueError("Для --apply обязателен --backup с новым именем файла")
        if args.backup.resolve() == args.report.resolve():
            raise ValueError("Резервная копия и отчёт должны быть разными файлами")
    if args.snapshot:
        if args.apply:
            raise ValueError("--snapshot доступен только для dry-run")
        snapshot = json_util.loads(args.snapshot.read_text(encoding="utf-8"))
        report = plan_membership_tags(snapshot["teams"], snapshot["memberships"], snapshot["people"])
        report["mode"] = "dry-run"
        write_json(args.report, report)
    else:
        from dotenv import load_dotenv
        from utils.database import close_db, get_db
        load_dotenv()
        db = await get_db()
        try:
            expected_db = getattr(args, "expected_db", DEFAULT_DATABASE)
            if db.name != expected_db:
                raise ValueError(f"Подключена БД {db.name}, ожидалась {expected_db}")
            snapshot = {name: await db[name].find({}).to_list(None) for name in ("teams", "memberships", "people")}
            report = plan_membership_tags(snapshot["teams"], snapshot["memberships"], snapshot["people"])
            report["mode"] = "dry-run"
            write_json(args.report, report)
            if args.apply:
                if report["changes"]:
                    write_json(args.backup, snapshot, exclusive=True)
                report.update(mode="apply", backup=str(args.backup) if report["changes"] else None, applied=[])
                write_json(args.report, report)
                try:
                    for change in report["changes"]:
                        actual = await sync_membership_tags(db, [change["team_id"]])
                        report["applied"].extend(actual)
                        write_json(args.report, report)
                finally:
                    # Also on replay or an interruption between a DB write and
                    # recording its result in the report.
                    from services.cache import cache_service
                    await cache_service.invalidate_everywhere(db)
                current_teams = await db.teams.find({}).to_list(None)
                current_memberships = await db.memberships.find({}).to_list(None)
                current_people = await db.people.find({}).to_list(None)
                report["remaining"] = plan_membership_tags(current_teams, current_memberships, current_people)["summary"]
                write_json(args.report, report)
        finally:
            await close_db()
    print(json_util.dumps(report["summary"], ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--expected-db", default=DEFAULT_DATABASE, help="Проверить имя БД, выбранной окружением")
    asyncio.run(main(parser.parse_args()))
