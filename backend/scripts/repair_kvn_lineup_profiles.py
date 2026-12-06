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


NGU_2_ID = "b84fddd8-26ac-4cbe-8208-30d9db122710"
NGU_HISTORY_ID = "250d2f95-0d02-4ac7-af2c-fbb41d06a2bf"
NGU_TIMELINE_ID = "e011544a-c669-4b6d-b6be-2553e278bfb2"
NGU_1997_BEFORE = (
    '<p>Архив карточки упоминает поездку команды в Юрмалу. В опубликованном '
    '<a href="https://kvn.ru/news/14227">списке участников фестиваля 1997 года</a> '
    'НГУ отсутствует. Участие требует подтверждения.</p>'
)
NGU_1997_AFTER = (
    '<p>2 августа 1997 года второй состав НГУ выступил на музыкальном фестивале '
    '<a href="/kvn/golosyashiy-kivin">«Голосящий КиВиН»</a> в Юрмале. '
    'Выступление команды сохранилось в '
    '<a href="https://www.youtube.com/watch?v=w4-fwoZ6QX8&amp;t=1921s">'
    'архивной видеозаписи</a>.</p>'
)
NGU_1997_EVENT = {
    "year": "1997", "date": "", "title": "Участие в фестивале «Голосящий КиВиН»",
    "description": "2 августа — выступление на музыкальном фестивале в Юрмале.",
}
TATARS_1_ID = "8f952830-d6e7-4bcc-ab79-0f68abedfa8f"
TATARS_OUL_PREVIOUS_HASHES = {
    ("modules", "998d89df-9802-41ba-baec-2ce7b4c8df8c", "data", "events"):
        "5a8987bf59bf2234cd3656c79ba0b47375e40e4229da2912f0cd64d4e405b3ad",
    ("modules", "c75c6727-0168-4953-8f30-36065d736ff8", "data", "content"):
        "d5b546ad6d30f5c270f93191b67014aed155763b699073338dfe2da9c03297e0",
}


def ngu_1997_changes(original):
    """Меняет только проверенный абзац и событие второго НГУ; повторный запуск пуст."""
    if (original.get("_id") != NGU_2_ID or original.get("slug") != "ngu-2"
            or original.get("status") != "published" or original.get("show_id")
            or original.get("team_type", "kvn") != "kvn"):
        raise ValueError("Не подтверждена опубликованная карточка второго состава НГУ")
    modules = copy.deepcopy(original.get("modules", []))
    selected = {}
    for module_id, module_type in ((NGU_HISTORY_ID, "text_block"), (NGU_TIMELINE_ID, "timeline")):
        matches = [m for m in modules if m.get("id") == module_id and m.get("type") == module_type]
        if len(matches) != 1 or sum(m.get("id") == module_id for m in modules) != 1:
            raise ValueError("Изменился модуль истории или хронологии НГУ")
        selected[module_id] = matches[0]["data"]
    history = selected[NGU_HISTORY_ID].get("content")
    if not isinstance(history, str) or (history.count(NGU_1997_BEFORE), history.count(NGU_1997_AFTER)) not in ((1, 0), (0, 1)):
        raise ValueError("Изменился проверенный абзац о фестивале НГУ 1997 года")
    selected[NGU_HISTORY_ID]["content"] = history.replace(NGU_1997_BEFORE, NGU_1997_AFTER)
    events = selected[NGU_TIMELINE_ID].get("events")
    if not isinstance(events, list) or any(not isinstance(event, dict) for event in events):
        raise ValueError("Изменилась хронология НГУ")
    semifinal = [i for i, event in enumerate(events) if str(event.get("year")) == "1997"
                 and event.get("title") == "Полуфинал Высшей лиги"]
    if len(semifinal) != 1:
        raise ValueError("Не найдено единственное событие полуфинала НГУ 1997 года")
    related = [event for event in events if str(event.get("year")) == "1997"
               and any(word in (str(event.get("title", "")) + str(event.get("description", ""))).casefold()
                       for word in ("кивин", "юрмал"))]
    if related and related != [NGU_1997_EVENT]:
        raise ValueError("Участие НГУ в фестивале 1997 года уже описано иначе")
    if not related:
        events.insert(semifinal[0], copy.deepcopy(NGU_1997_EVENT))
    elif events.index(NGU_1997_EVENT) != semifinal[0] - 1:
        raise ValueError("Событие Юрмалы должно предшествовать полуфиналу НГУ 1997 года")
    return {"modules": modules} if modules != original["modules"] else {}


def _ngu_confirmed_profile_value(document, keys, value):
    """Старый replay узнаёт ровно подтверждённое дополнение от 6 декабря."""
    if document.get("_id") != NGU_2_ID or document.get("slug") != "ngu-2":
        return value
    if keys == ["modules", NGU_HISTORY_ID, "data", "content"] and isinstance(value, str):
        if value.count(NGU_1997_AFTER) == 1 and NGU_1997_BEFORE not in value:
            return value.replace(NGU_1997_AFTER, NGU_1997_BEFORE)
    if keys == ["modules", NGU_TIMELINE_ID, "data", "events"] and isinstance(value, list):
        if value.count(NGU_1997_EVENT) == 1:
            return [event for event in value if event != NGU_1997_EVENT]
    return value


def fingerprint(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def edit_document(original, edits):
    document = copy.deepcopy(original)
    for edit in edits:
        keys = edit["path"]
        accepted_before_hashes = {edit["before_hash"]}
        if "previous_after_hash" in edit:
            expected = TATARS_OUL_PREVIOUS_HASHES.get(tuple(keys))
            if (original.get("_id") != TATARS_1_ID or original.get("slug") != "4-tatarina"
                    or expected is None or edit["previous_after_hash"] != expected
                    or sum(module.get("id") == keys[1] for module in original.get("modules", [])) != 1):
                raise ValueError("Не подтверждена предыдущая редакция поля ОУЛ-2000")
            accepted_before_hashes.add(expected)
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
        # Подтверждённое позже участие не откатывается пакетом от 2 декабря.
        if fingerprint(_ngu_confirmed_profile_value(original, keys, value)) == edit["after_hash"]:
            continue
        if fingerprint(value) not in accepted_before_hashes:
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


async def run_selected_profile(package, report, apply, slug, revisions_only=False):
    """Only guarded editorial fields; no historical card/roster/tag side effects."""
    documents = [item for item in package["documents"] if item["slug"] == slug]
    if not documents:
        raise ValueError(f"Не найден slug в редакционном пакете: {slug}")
    if revisions_only:
        documents = [{**item, "edits": [edit for edit in item["edits"] if "previous_after_hash" in edit]}
                     for item in documents]
        documents = [item for item in documents if item["edits"]]
        if not documents:
            raise ValueError(f"Для slug нет поздних редакций с previous_after_hash: {slug}")
    db = await get_db()
    try:
        plan = []
        for item in documents:
            original = await db[item["collection"]].find_one({"_id": item["id"], "slug": slug})
            if not original:
                raise ValueError(f"Отсутствует {item['collection']}/{slug}")
            changes = edit_document(original, item["edits"])
            if changes:
                if "primary_tag" in changes:
                    await check_primary_tag_duplicate(item["collection"], changes["primary_tag"], item["id"])
                plan.append({"collection": item["collection"], "slug": slug, "id": item["id"],
                             "before": {key: original.get(key) for key in changes}, "after": changes})
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Правки документов: {len(plan)}. Новая карточка: 0.")
        if apply and plan:
            await apply_plan(report)
    finally:
        await close_db()


async def run(report, apply, slug=None, revisions_only=False):
    data_dir = ROOT / "data"
    package = json.loads((data_dir / "kvn_lineup_profiles.json").read_text(encoding="utf-8"))
    if revisions_only and slug is None:
        raise ValueError("--revisions-only требует явный --slug")
    if slug is not None:
        return await run_selected_profile(package, report, apply, slug, revisions_only)
    profkom = Team.model_validate_json((data_dir / "kvn_profkom_team.json").read_text(encoding="utf-8"))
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
    parser.add_argument("--slug", help="Проверить только редакционные поля выбранной страницы, без создания карточек и переноса составов.")
    parser.add_argument("--revisions-only", action="store_true", help="Только поздние редакции с previous_after_hash; требуется --slug.")
    args = parser.parse_args()
    asyncio.run(run(args.report, args.apply, args.slug, args.revisions_only))
