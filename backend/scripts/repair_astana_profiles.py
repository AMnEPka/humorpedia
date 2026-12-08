"""Карточки составов Астаны и связанные уточнения архива, 6 декабря 2026."""
import argparse
import asyncio
import json
from pathlib import Path

from bson import json_util

from scripts.normalize_editorial_quotes import apply_plan
from scripts.repair_kvn_lineup_profiles import edit_document, fingerprint
from services.competitions import page_filter
from utils.database import close_db, get_db


PACKAGE = Path(__file__).resolve().parents[1] / "data" / "kvn_astana_profiles_20261206.json"


def profile_changes(document, spec):
    changes = edit_document(document, spec["edits"])
    # У ранней Астаны сохранилась сгенерированная до разделения таблица игр.
    # Живой список формируется из протоколов. Остальные модули сохраняются.
    for obsolete in spec.get("obsolete_game_tables", []):
        modules = changes.get("modules", document["modules"])
        found = [module for module in modules if module.get("id") == obsolete["id"]]
        if found:
            if (len(found) != 1 or fingerprint(found[0]) != obsolete["hash"]
                    or found[0].get("data", {}).get("auto_generated") is not True):
                raise ValueError(f"Изменилась архивная таблица игр: {document['slug']}")
            changes["modules"] = [module for module in modules if module.get("id") != obsolete["id"]]
    return changes


async def run(report, database, apply):
    package = json.loads(PACKAGE.read_text(encoding="utf-8"))
    db = await get_db()
    try:
        if db.name != database:
            raise ValueError(f"Ожидалась база {database}, подключена {db.name}")
        plan = []
        for spec in package["documents"]:
            query = {**page_filter(spec["id"]), "slug": spec["slug"], "status": "published"}
            matches = await db[spec["collection"]].find(query).limit(2).to_list(None)
            if len(matches) != 1:
                raise ValueError(f"Не удалось однозначно определить страницу {spec['slug']}")
            doc = matches[0]
            changes = profile_changes(doc, spec)
            if changes:
                plan.append({"collection": spec["collection"], "id": doc["_id"], "slug": doc["slug"],
                             "before": {"slug": doc["slug"], "status": doc["status"],
                                        **{key: doc[key] for key in changes}}, "after": changes})
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json_util.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        if apply and plan:
            await apply_plan(report)
        print(json.dumps({"documents": len(plan), "slugs": [row["slug"] for row in plan]}, ensure_ascii=False))
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--database", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.report, args.database, args.apply))
