"""Перенос согласованных составов КВН и «Сборной Москвы» от 6 декабря 2026 года."""
import argparse
import asyncio
import json
from pathlib import Path

from bson import json_util
from pymongo.errors import DuplicateKeyError

from scripts.repair_kvn_lineup_profiles import edit_document, fingerprint
from services.cache import cache_service
from services.membership_tags import PERSON_TAG_FIELDS, sync_membership_tags, team_membership_tag_plan
from services.memberships import PersonLookup, find_roster_modules, memberships_from_team, now_iso
from utils.database import close_db, get_db


MANIFEST = Path(__file__).resolve().parents[1] / "data" / "roster_transfer_20261206.json"
# Редакторские подтверждения относятся к участнику конкретной команды.
REVIEWED_LINKS = {
    "moskva": {"Петя Шевлоков": "petr-shevlokov", "Елизавета Коноваленко": "liza-konovalenko"},
    "mify-drevney-gretsii": {"Ольга Корнеева": "olga-korneeva"},
}


async def plan_team(db, spec, people, lookup):
    team = await db.teams.find_one({"_id": spec["id"], "slug": spec["slug"], "status": "published"})
    if not team:
        raise ValueError(f"Не найдена опубликованная команда {spec['slug']}")
    changes = edit_document(team, spec.get("edits", []))
    updated = {**team, **changes}
    # Новая редакторская сверка может уточнить уже перенесённую строку.
    # Сравниваем прежнюю запись целиком, чтобы сохранить последующие ручные решения.
    review = edit_document(updated, spec.get("review_edits", []))
    previous = {}
    if review:
        previous = {r["_id"]: r for r in memberships_from_team(updated, lookup)[0]}
        changes.update(review)
        updated = {**updated, **review}
    blocks = find_roster_modules(updated)
    if fingerprint(blocks) != spec["roster_hash"]:
        raise ValueError(f"Блоки состава изменились: {team['slug']}")
    desired, report = memberships_from_team(updated, lookup)
    if len(desired) != spec["rows"] or len({row["_id"] for row in desired}) != len(desired):
        raise ValueError(f"Число строк расходится с источником: {team['slug']}")
    reviewed_links = REVIEWED_LINKS.get(spec["slug"])
    if reviewed_links:
        for row in desired:
            slug = reviewed_links.get(row["person_name"])
            if slug:
                if row["person_slug"] != slug or not row["person_id"] or row["person_id"] != lookup.by_slug.get(slug):
                    raise ValueError(f"Изменилась проверенная ссылка: {row['person_name']}")
                row.update(matched_by="manual", link_review_status="confirmed")
    existing = await db.memberships.find({"team_id": team["_id"]}).to_list(None)
    by_id = {row["_id"]: row for row in desired}
    remaining = set(by_id)
    corrections = []
    for actual in existing:
        expected = by_id.get(actual["_id"])
        if not expected or actual.get("person_link_disabled"):
            raise ValueError(f"Состав уже редактировался: {team['slug']} / {actual.get('person_name')}")
        delta = {k: v for k, v in expected.items() if actual.get(k) != v}
        if delta:
            old = previous.get(actual["_id"])
            if not old or any(actual.get(k) != v for k, v in old.items()):
                raise ValueError(f"Состав уже редактировался: {team['slug']} / {actual.get('person_name')}")
            corrections.append((old, delta))
        remaining.remove(actual["_id"])
    metadata = [{k: block[k] for k in ("module_id", "complete", "count", "roster_section") if k in block}
                for block in report]
    if team.get("roster_import") == metadata:
        if remaining:
            raise ValueError(f"После завершения переноса из состава удалены записи: {team['slug']}")
    else:
        changes["roster_import"] = metadata
    tags = team_membership_tag_plan(team, desired, people, lookup)
    return team, existing, changes, [r for r in desired if r["_id"] in remaining], tags, corrections


async def run(group, backup, database):
    specs = [s for s in json.loads(MANIFEST.read_text(encoding="utf-8")) if group in ("all", s["group"])]
    db = await get_db()
    try:
        if backup and db.name != database:
            raise ValueError(f"Ожидается база {database}, подключена {db.name}")
        people = await db.people.find({}, PERSON_TAG_FIELDS).to_list(None)
        lookup = PersonLookup(people)
        plans = [await plan_team(db, spec, people, lookup) for spec in specs]
        pending = [p for p in plans if p[2] or p[3] or p[5] or p[4]["tags"] != (p[0].get("tags") or [])
                   or p[4]["membership_tags"] != (p[0].get("membership_tags") or [])]
        print(f"Команд проверено {len(plans)}, требуют переноса {len(pending)}; "
              f"новых строк {sum(len(p[3]) for p in pending)}, исправлений {sum(len(p[5]) for p in pending)}, "
              f"новых тегов {sum(len(p[4]['added']) for p in pending)}.")
        if not backup or not pending:
            return
        names = sorted({tag for p in pending for tag in p[4]["added"]})
        snapshot = {"database": db.name, "group": group, "teams": [p[0] for p in pending],
                    "memberships": [r for p in pending for r in p[1]],
                    "tags": await db.tags.find({"name": {"$in": names}}).to_list(None)}
        backup.parent.mkdir(parents=True, exist_ok=True)
        with backup.open("x", encoding="utf-8") as stream:
            stream.write(json_util.dumps(snapshot, ensure_ascii=False))

        try:
            # Вставляем только недостающие записи. Частичный запуск можно продолжить с новым снимком.
            for team, _, changes, rows, _, corrections in pending:
                guard = {"_id": team["_id"], "modules": team["modules"],
                         "roster_import": team.get("roster_import", {"$exists": False})}
                if not await db.teams.find_one(guard, {"_id": 1}):
                    raise ValueError(f"Команда изменилась во время переноса: {team['slug']}")
                for old, delta in corrections:
                    result = await db.memberships.update_one(
                        {**old, "person_link_disabled": {"$ne": True}},
                        {"$set": {**delta, "updated_at": now_iso()}},
                    )
                    if not result.matched_count:
                        raise ValueError(f"Строка состава изменилась во время переноса: {old['person_name']}")
                for row in rows:
                    try:
                        await db.memberships.insert_one({**row, "created_at": now_iso(), "updated_at": now_iso()})
                    except DuplicateKeyError:
                        actual = await db.memberships.find_one({"_id": row["_id"]})
                        if not actual or any(actual.get(k) != v for k, v in row.items()) or actual.get("person_link_disabled"):
                            raise
                # Метаданные полного состава фиксируются после последней строки. Это отличает
                # остановившийся перенос от последующего удаления участника редактором.
                if changes and not (await db.teams.update_one(guard, {"$set": changes})).matched_count:
                    raise ValueError(f"Команда изменилась во время переноса: {team['slug']}")
                await sync_membership_tags(db, [team["_id"]])
        finally:
            await cache_service.invalidate_everywhere(db)
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=("complete", "mixed", "moscow", "all"), default="all")
    parser.add_argument("--database", default="humorpedia_unified", help="Ожидаемое имя базы при записи.")
    parser.add_argument("--apply-with-backup", metavar="NEW_FILE", type=Path,
                        help="Применить, записав снимок в новый файл. По умолчанию только сверка.")
    args = parser.parse_args()
    asyncio.run(run(args.group, args.apply_with_backup, args.database))
