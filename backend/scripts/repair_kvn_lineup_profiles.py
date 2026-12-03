"""Редакционные правки карточек и архивов КВН от 2 декабря 2026 года."""
import argparse
import asyncio
import copy
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models.content import Team
from scripts.normalize_editorial_quotes import apply_plan
from services.cache import cache_service
from services.crud import check_primary_tag_duplicate, create_content
from services.memberships import import_team_rosters, load_person_lookup, memberships_from_team
from services.tags import tag_service
from utils.database import close_db, get_db


def fingerprint(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def edit_document(original, edits):
    document = copy.deepcopy(original)
    for edit in edits:
        keys = edit["path"]
        parent = document
        for key in keys[:-1]:
            if isinstance(parent, list):
                parent = next(module for module in parent if module["id"] == key)
            else:
                parent = parent[key]
        key = keys[-1]
        if isinstance(parent, list):
            # Добавление блока по его постоянному ID сохраняет остальные блоки и порядок.
            value = next((module for module in parent if module["id"] == key), None)
        else:
            value = parent.get(key)
        if fingerprint(value) == edit["after_hash"]:
            continue
        if fingerprint(value) != edit["before_hash"]:
            raise ValueError(f"Редакционное поле изменилось: {document['slug']} / {' / '.join(keys)}")
        if "replace" in edit:
            updated = value
            for old, new, count in edit["replace"]:
                if updated.count(old) != count:
                    raise ValueError(f"Неожиданное число совпадений в {document['slug']}")
                updated = updated.replace(old, new)
        else:
            updated = edit["value"]
        if fingerprint(updated) != edit["after_hash"]:
            raise ValueError(f"Не совпал результат для {document['slug']} / {keys}")
        if isinstance(parent, list):
            parent.append(updated)
        else:
            parent[key] = updated
    fields = {edit["path"][0] for edit in edits}
    return {field: document[field] for field in sorted(fields) if document.get(field) != original.get(field)}


async def run(report, apply):
    data_dir = ROOT / "data"
    profkom = Team.model_validate_json((data_dir / "kvn_profkom_team.json").read_text(encoding="utf-8"))
    package = json.loads((data_dir / "kvn_lineup_profiles.json").read_text(encoding="utf-8"))
    db = await get_db()
    try:
        existing = await db.teams.find_one({"$or": [{"slug": profkom.slug}, {"_id": profkom.id},
                                                    {"name": profkom.name}, {"title": profkom.title}]})
        if existing and (existing["_id"], existing["slug"]) != (profkom.id, profkom.slug):
            raise ValueError("Для Профкома уже существует другая карточка")
        plan = []
        for item in package["documents"]:
            collection = item["collection"]
            original = await db[collection].find_one({"_id": item["id"], "slug": item["slug"]})
            if not original:
                raise ValueError(f"Отсутствует {collection}/{item['slug']}")
            changes = edit_document(original, item["edits"])
            if changes:
                if "primary_tag" in changes:
                    await check_primary_tag_duplicate(collection, changes["primary_tag"], item["id"])
                plan.append({"collection": collection, "slug": item["slug"], "id": item["id"],
                             "before": {k: original.get(k) for k in changes}, "after": changes})
        ngu = await db.teams.find_one({"slug": "ngu"})
        roster_plan = next((item for item in plan if item["collection"] == "teams" and item["slug"] == "ngu"), {})
        candidate = {**ngu, **roster_plan.get("after", {})}
        desired, blocks = memberships_from_team(candidate, await load_person_lookup(db))
        if len(desired) != 33 or len(blocks) != 1 or not blocks[0]["complete"]:
            raise ValueError("Не удалось восстановить 33 отдельных имени первого состава НГУ")
        actual = await db.memberships.find({"team_id": ngu["_id"], "source": "roster_text"}).to_list(None)
        keys = ("person_name", "roles", "note", "from_year", "to_year", "order")
        def projection(rows):
            return {row["_id"]: [row.get(key) for key in keys] for row in rows}
        rebuild_roster = projection(desired) != projection(actual)
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Правки документов: {len(plan)}. Новая карточка: {int(not existing)}.")
        if apply and not existing:
            await create_content("teams", profkom, published_status="published")
            await cache_service.invalidate_everywhere(db)
        if apply and plan:
            await apply_plan(report)
            db = await get_db()
        # Имена поколений должны находиться и в каталоге тегов после частичного запуска.
        if apply:
            for name in package["index_tags"]:
                if not await db.tags.find_one({"name": name}, {"_id": 1}):
                    await tag_service.sync_tags([name])
                count = sum([await db[coll].count_documents({"tags": name}) for coll in
                             ("people", "teams", "shows", "kvn", "articles", "news", "quizzes", "wiki")])
                await db.tags.update_one({"name": name, "usage_count": {"$ne": count}},
                                         {"$set": {"usage_count": count}})
        if rebuild_roster:
            print(f"Импорт состава НГУ: {len(actual)} → {len(desired)}.")
            if apply:
                current = await db.teams.find_one({"_id": ngu["_id"]})
                if current.get("modules") != candidate.get("modules"):
                    raise ValueError("Состав НГУ изменился во время исправления")
                await import_team_rosters(db, current)
                await cache_service.invalidate_everywhere(db)
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.report, args.apply))
