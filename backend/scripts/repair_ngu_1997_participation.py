"""Подтверждённое участие второго состава НГУ в Юрмале-1997, без присвоения наград.

По умолчанию только dry-run. --apply записывает план с прежними модулями,
затем применяет его с CAS, журналом восстановления и сбросом общего кэша.
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.normalize_editorial_quotes import apply_plan
from scripts.repair_kvn_lineup_profiles import NGU_2_ID, ngu_1997_changes
from utils.database import close_db, get_db


SOURCES = [
    {"url": "https://www.youtube.com/watch?v=w4-fwoZ6QX8&t=1921s",
     "evidence": "В начале выступления титр 1997 и НГУ."},
    {"url": "https://www.youtube.com/watch?v=w4-fwoZ6QX8&t=2328s",
     "evidence": "С 38:48 прямо упоминается юрмальский фестиваль."},
    {"url": "https://kvn.ru/news/14227",
     "evidence": "Фестиваль состоялся 2 августа 1997 года, полуфинал НГУ — 25 октября."},
]


async def run(report, apply=False, database="humorpedia_unified"):
    db = await get_db()
    try:
        if db.name != database:
            raise ValueError(f"Ожидалась база {database}, подключена {db.name}")
        team = await db.teams.find_one({"_id": NGU_2_ID, "slug": "ngu-2"})
        if not team:
            raise ValueError("Не найдена карточка второго состава НГУ")
        changes = ngu_1997_changes(team)
        plan = [{
            "collection": "teams", "id": NGU_2_ID, "slug": "ngu-2", "sources": SOURCES,
            "before": {"modules": team["modules"], "slug": "ngu-2", "status": "published"},
            "after": changes,
        }] if changes else []
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"mode": "apply" if apply else "dry-run", "database": db.name,
                          "documents": len(plan), "report": str(report), "sources": SOURCES}, ensure_ascii=False))
        if apply and plan:
            await apply_plan(report)
        return plan
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--database", default="humorpedia_unified")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.report, args.apply, args.database))
