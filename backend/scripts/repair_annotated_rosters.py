"""Адресное восстановление людей и пояснений в 14 составах от 6 декабря 2026 года.

По умолчанию только план. Запись требует ожидаемую базу и новый файл снимка.
--source-snapshot позволяет проверить выгрузку полностью без подключения к MongoDB.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "data" / "annotated_rosters_20261206.json"
REPAIR_FIELD = "annotated_roster_repair"


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def membership_fingerprint(rows):
    return fingerprint(sorted(({key: value for key, value in row.items() if key not in {"created_at", "updated_at"}}
                               for row in rows), key=lambda row: str(row["_id"])))


def _metadata(report):
    return [{key: block[key] for key in ("module_id", "complete", "count", "roster_section") if key in block}
            for block in report]


def build_plan(config, teams, memberships, people):
    """Чистая функция: проверяет всю партию до любых записей и сохраняет IDs и решения."""
    from services.memberships import PersonLookup, SOURCE_ROSTER, plan_roster_import

    if config.get("version") != 1:
        raise ValueError("Неизвестная версия плана составов")
    people_by_slug = {person["slug"]: person for person in people if person.get("slug")}
    teams_by_id = {team["_id"]: team for team in teams}
    lookup = PersonLookup(people)
    plan = {"version": 1, "repair": "annotated_rosters", "config_hash": fingerprint(config), "checked": len(config["documents"]),
            "teams": [], "unresolved": config.get("unresolved", [])}
    for spec in config["documents"]:
        team = teams_by_id.get(spec["id"])
        if not team or (team.get("slug"), team.get("show_id"), team.get("status")) != (spec["slug"], spec.get("show_id"), "published"):
            raise ValueError(f"Изменилась карточка команды: {spec['slug']}")
        for target in spec.get("person_targets", []):
            person = people_by_slug.get(target["slug"])
            if not person or person["_id"] != target["id"] or person.get("status") != "published":
                raise ValueError(f"Изменилась подтверждённая ссылка: {spec['slug']} / {target['slug']}")
        before_rows = [copy.deepcopy(row) for row in memberships if row.get("team_id") == team["_id"]]
        after_team = copy.deepcopy(team)
        for edit in spec["modules"]:
            module = next((module for module in after_team.get("modules", []) if module.get("id") == edit["id"]), None)
            if not module or module.get("type") != "text_block":
                raise ValueError(f"Изменился блок состава: {spec['slug']}")
            content = (module.get("data") or {}).get("content")
            if fingerprint(content) not in {edit["before_hash"], fingerprint(edit["after"])}:
                raise ValueError(f"Исходный HTML изменился: {spec['slug']}")
            module["data"]["content"] = edit["after"]
        receipt = team.get(REPAIR_FIELD)
        if receipt:
            if receipt.get("config_hash") != fingerprint(spec) or any(
                next(module for module in team["modules"] if module["id"] == edit["id"])["data"]["content"] != edit["after"]
                for edit in spec["modules"]
            ) or membership_fingerprint(before_rows) != receipt.get("memberships_hash"):
                raise ValueError(f"После исправления состав редактировался: {spec['slug']}")
            continue
        if membership_fingerprint(before_rows) != spec["before_memberships_hash"]:
            raise ValueError(f"Состав редактировался после исходной выгрузки: {spec['slug']}")
        adjusted = copy.deepcopy(before_rows)
        for annotation in spec.get("manual_annotations", []):
            row = next((row for row in adjusted if row["_id"] == annotation["id"]), None)
            if not row or row.get("source") != "manual":
                raise ValueError(f"Изменилась ручная запись: {spec['slug']}")
            row.update(annotation["fields"])
        projected, report = plan_roster_import(after_team, adjusted, lookup)
        after_rows = projected + [row for row in adjusted if row.get("source") != SOURCE_ROSTER]
        if len(after_rows) != spec["expected_count"] or len({row["_id"] for row in after_rows}) != len(after_rows):
            raise ValueError(f"Не совпало число людей: {spec['slug']} / {len(after_rows)}")
        by_id = {row["_id"]: row for row in after_rows}
        before_by_id = {row["_id"]: row for row in before_rows}
        removed = [row for row in before_rows if row["_id"] not in by_id]
        if any(row["_id"] not in spec.get("allowed_removals", []) or row.get("source") != SOURCE_ROSTER for row in removed):
            raise ValueError(f"Запрещено удалять запись состава: {spec['slug']}")
        after_team["roster_import"] = _metadata(report)
        after_team[REPAIR_FIELD] = {"version": 1, "config_hash": fingerprint(spec), "memberships_hash": membership_fingerprint(after_rows)}
        updates = [{"before": before_by_id[row["_id"]], "after": row} for row in after_rows
                   if row["_id"] in before_by_id and membership_fingerprint([row]) != membership_fingerprint([before_by_id[row["_id"]]])]
        plan["teams"].append({"slug": spec["slug"], "before_team": copy.deepcopy(team), "after_team": after_team,
                              "before_memberships": before_rows, "after_memberships": after_rows,
                              "insert": [row for row in after_rows if row["_id"] not in before_by_id],
                              "update": updates, "delete": removed, "blocks": report})
    return plan


def resume_plan(config, saved, teams, memberships, people):
    """Возобновить только точные исходные/целевые состояния из обязательного снимка."""
    if saved.get("config_hash") != fingerprint(config):
        raise ValueError("Конфигурация возобновления изменилась")
    specs = {spec["id"]: spec for spec in config["documents"]}
    people_by_slug = {person.get("slug"): person for person in people}
    teams_by_id = {team["_id"]: team for team in teams}
    pending = []
    for original in saved["teams"]:
        before, target = original["before_team"], original["after_team"]
        spec = specs[before["_id"]]
        current = teams_by_id.get(before["_id"])
        if not current or (current.get("slug"), current.get("show_id"), current.get("status")) != (spec["slug"], spec.get("show_id"), "published"):
            raise ValueError(f"Карточка редактировалась: {spec['slug']}")
        for reference in spec.get("person_targets", []):
            person = people_by_slug.get(reference["slug"])
            if not person or person["_id"] != reference["id"] or person.get("status") != "published":
                raise ValueError(f"Изменилась подтверждённая ссылка: {spec['slug']}")
        state = lambda doc, key: (key in doc, doc.get(key))
        source_fields = ("modules", "roster_import")
        source_before = all(state(current, key) == state(before, key) for key in source_fields)
        source_after = all(state(current, key) == state(target, key) for key in source_fields)
        receipt_before = state(current, REPAIR_FIELD) == state(before, REPAIR_FIELD)
        receipt_after = state(current, REPAIR_FIELD) == state(target, REPAIR_FIELD)
        if not ((source_before and receipt_before) or (source_after and (receipt_before or receipt_after))):
            raise ValueError(f"HTML или метаданные редактировались: {spec['slug']}")
        actual = [copy.deepcopy(row) for row in memberships if row.get("team_id") == before["_id"]]
        if receipt_after:
            if membership_fingerprint(actual) != membership_fingerprint(original["after_memberships"]):
                raise ValueError(f"После завершения состав редактировался: {spec['slug']}")
            continue
        actual_by_id = {row["_id"]: row for row in actual}
        old_by_id = {row["_id"]: row for row in original["before_memberships"]}
        wanted = {row["_id"]: row for row in original["after_memberships"]}
        for key in actual_by_id.keys() | old_by_id.keys() | wanted.keys():
            row, old, after = actual_by_id.get(key), old_by_id.get(key), wanted.get(key)
            if row is None:
                valid = old is None or after is None
            else:
                valid = any(option is not None and membership_fingerprint([row]) == membership_fingerprint([option])
                            for option in (old, after))
            if not valid:
                raise ValueError(f"Запись состава редактировалась: {spec['slug']} / {key}")
        after_team = copy.deepcopy(current)
        after_team.update({key: copy.deepcopy(target[key]) for key in (*source_fields, REPAIR_FIELD)})
        pending.append({**original, "before_team": copy.deepcopy(current), "after_team": after_team,
                        "before_memberships": actual,
                        "insert": [row for key, row in wanted.items() if key not in actual_by_id],
                        "update": [{"before": actual_by_id[key], "after": row} for key, row in wanted.items()
                                   if key in actual_by_id and membership_fingerprint([row]) != membership_fingerprint([actual_by_id[key]])],
                        "delete": [row for key, row in actual_by_id.items() if key not in wanted]})
    return {**saved, "teams": pending}


def _team_guard(team, keys=("modules", "roster_import", REPAIR_FIELD)):
    return {"_id": team["_id"], **{key: team[key] if key in team else {"$exists": False} for key in keys}}


async def apply_plan(db, plan, backup, expected_database):
    """Применяет проверенный план; первая запись всегда полный снимок в новый файл."""
    from bson import json_util
    from services.membership_tags import sync_membership_tags
    from services.memberships import now_iso
    from services.cache import cache_service

    if db.name != expected_database:
        raise ValueError(f"Ожидается база {expected_database}, подключена {db.name}")
    if not plan["teams"]:
        return
    names = {tag for item in plan["teams"] for tag in item["before_team"].get("tags", [])}
    person_ids = {row.get("person_id") for item in plan["teams"] for row in item["after_memberships"] if row.get("person_id")}
    people = await db.people.find({"_id": {"$in": list(person_ids)}}).to_list(None)
    names.update(person.get("primary_tag") for person in people if person.get("primary_tag"))
    snapshot = {"database": db.name, "repair": "annotated_rosters", "plan": plan,
                "teams": [item["before_team"] for item in plan["teams"]],
                "memberships": [row for item in plan["teams"] for row in item["before_memberships"]],
                "tags": await db.tags.find({"name": {"$in": sorted(names)}}).to_list(None)}
    backup.parent.mkdir(parents=True, exist_ok=True)
    with backup.open("x", encoding="utf-8") as stream:
        stream.write(json_util.dumps(snapshot, ensure_ascii=False))
    changed = False
    try:
        for item in plan["teams"]:
            before, after = item["before_team"], item["after_team"]
            if not await db.teams.find_one(_team_guard(before)):
                raise ValueError(f"Карточка изменилась во время исправления: {item['slug']}")
            current = await db.memberships.find({"team_id": before["_id"]}).to_list(None)
            if membership_fingerprint(current) != membership_fingerprint(item["before_memberships"]):
                raise ValueError(f"Состав изменился во время исправления: {item['slug']}")
            for row in item["insert"]:
                await db.memberships.insert_one({**row, "created_at": now_iso(), "updated_at": now_iso()})
                changed = True
            for update in item["update"]:
                fields = {key: value for key, value in update["after"].items() if key != "_id"}
                if not (await db.memberships.update_one(update["before"], {"$set": {**fields, "updated_at": now_iso()}})).matched_count:
                    raise ValueError(f"Запись редактировалась во время исправления: {item['slug']}")
                changed = True
            for row in item["delete"]:
                if not (await db.memberships.delete_one(row)).deleted_count:
                    raise ValueError(f"Удаляемая строка редактировалась: {item['slug']}")
                changed = True
            fields = {key: after[key] for key in ("modules", "roster_import")}
            if not (await db.teams.update_one(_team_guard(before), {"$set": fields})).matched_count:
                raise ValueError(f"Карточка редактировалась во время исправления: {item['slug']}")
            changed = True
            await sync_membership_tags(db, [before["_id"]])
            final_guard = _team_guard({**before, **fields})
            if not (await db.teams.update_one(final_guard, {"$set": {REPAIR_FIELD: after[REPAIR_FIELD]}})).matched_count:
                raise ValueError(f"Карточка редактировалась при завершении: {item['slug']}")
    finally:
        if changed:
            await cache_service.invalidate_everywhere(db)


async def run(args):
    from bson import json_util

    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    saved = json_util.loads(args.resume_from.read_text(encoding="utf-8-sig")) if args.resume_from else None
    if args.source_snapshot:
        if args.apply_with_backup:
            raise ValueError("Offline-выгрузку нельзя применять к базе")
        source = json_util.loads(args.source_snapshot.read_text(encoding="utf-8-sig"))
        inputs = ([item["team"] for item in source["items"]], [row for item in source["items"] for row in item["memberships"]], source["people"])
        plan = resume_plan(config, saved["plan"], *inputs) if saved else build_plan(config, *inputs)
    else:
        from utils.database import get_db, close_db

        db = await get_db()
        try:
            ids = [item["id"] for item in config["documents"]]
            if saved and saved.get("database") != db.name:
                raise ValueError("Снимок относится к другой базе")
            inputs = (await db.teams.find({"_id": {"$in": ids}}).to_list(None),
                      await db.memberships.find({"team_id": {"$in": ids}}).to_list(None), await db.people.find({}).to_list(None))
            plan = resume_plan(config, saved["plan"], *inputs) if saved else build_plan(config, *inputs)
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json_util.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
            if args.apply_with_backup:
                await apply_plan(db, plan, args.apply_with_backup, args.database)
        finally:
            await close_db()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json_util.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Проверено команд: {plan['checked']}; требуют исправления: {len(plan['teams'])}; "
          f"добавить: {sum(len(item['insert']) for item in plan['teams'])}; "
          f"обновить: {sum(len(item['update']) for item in plan['teams'])}; "
          f"убрать ложных строк: {sum(len(item['delete']) for item in plan['teams'])}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--source-snapshot", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--database", default="humorpedia_unified")
    parser.add_argument("--apply-with-backup", type=Path)
    parser.add_argument("--resume-from", type=Path, help="Возобновить точный план из снимка прерванного применения.")
    asyncio.run(run(parser.parse_args()))
