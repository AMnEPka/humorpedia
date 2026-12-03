"""Восстановление пяти хронологий чемпионов КВН и одной опечатки в цитате."""
import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5


def champions_modules(modules, spec):
    blocks = spec["blocks"]
    anchors = [b["after_module_id"] for b in blocks]
    ordered = sorted(modules, key=lambda m: m["order"])
    found = [m for m in ordered if m["id"] in anchors]
    if (len(blocks) != 5 or [m["id"] for m in found] != anchors
            or any(m["type"] != "text_block" or m.get("visible") is False for m in found)):
        raise ValueError("Изменились вводные разделы пяти десятилетий")
    insertions = {}
    for block, anchor in zip(blocks, found):
        if anchor["data"].get("title") != block["title"]:
            raise ValueError("Изменился заголовок десятилетия")
        module_id = str(uuid5(NAMESPACE_URL, f"humorpedia/kvn/{spec['id']}/{anchor['id']}/timeline"))
        insertions[anchor["id"]] = {"id": module_id, "type": "timeline", "visible": True,
                                    "title": block["title"], "data": {"title": "", "events": block["events"]}}
    existing = [m for m in ordered if m["type"] == "timeline"]
    if existing:
        for anchor in found:
            index = ordered.index(anchor) + 1
            wanted = insertions[anchor["id"]]
            if index >= len(ordered) or any(ordered[index].get(k) != v for k, v in wanted.items()):
                raise ValueError("Хронология уже редактировалась, требуется сверка")
        return modules
    if any(m["id"] == new["id"] for m in modules for new in insertions.values()):
        raise ValueError("Идентификатор хронологии уже занят другим модулем")
    result = []
    for m in ordered:
        result.append({**m, "order": len(result) + 1})
        if m["id"] in insertions:
            result.append({**insertions[m["id"]], "order": len(result) + 1})
    return result


def team_modules(modules, spec):
    history, = [m for m in modules if m["id"] == spec["module_id"] and m["type"] == "text_block"]
    old, new = spec["before"], spec["after"]
    content = history["data"]["content"]
    if content.count(new) == 1 and old not in content:
        return modules
    if content.count(old) != 1 or new in content:
        raise ValueError("Исходная фраза команды «Не такая» изменилась")
    fixed = {**history, "data": {**history["data"], "content": content.replace(old, new, 1)}}
    return [fixed if m is history else m for m in modules]


async def run(package, apply):
    from services.cache import cache_service
    from utils.database import close_db, get_db

    db = await get_db()
    try:
        changes = []
        for collection, spec, restore in (("kvn", package["champions"], champions_modules),
                                          ("teams", package["typo"], team_modules)):
            identity = {"_id": spec["id"], "old_id": spec["old_id"], "slug": spec["slug"]}
            if collection == "teams":
                identity["show_id"] = None
            doc = await db[collection].find_one(identity, {"modules": 1})
            if not doc:
                raise ValueError(f"Не найдена исходная страница {spec['slug']}")
            fixed = restore(doc["modules"], spec)
            if fixed != doc["modules"]:
                changes.append((collection, {**identity, "modules": doc["modules"]}, fixed))
        print("Страниц к изменению:", len(changes), [criteria["slug"] for _, criteria, _ in changes])
        if apply and changes:
            try:
                for collection, criteria, fixed in changes:
                    fields = {"modules": fixed, "updated_at": datetime.now(timezone.utc).isoformat()}
                    result = await db[collection].update_one(criteria, {"$set": fields})
                    if result.matched_count != 1:
                        raise RuntimeError(f"Страница была изменена: {criteria['slug']}")
            finally:
                await cache_service.invalidate_everywhere(db)
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(json.loads(args.package.read_text(encoding="utf-8")), args.apply))
