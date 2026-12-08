"""Убрать лишнюю строку перед ссылкой на результаты шоу «Звёзды» (MODX 2152)."""
import argparse
import asyncio
from datetime import datetime, timezone
from pathlib import Path

from bson.json_util import dumps

from services.cache import cache_service
from utils.database import close_db, get_db


PARAGRAPH = "<p>Подробные результаты проекта, а также финала"
BEFORE = "</ul>\n<div>\xa0</div>\n" + PARAGRAPH
AFTER = "</ul>\n" + PARAGRAPH


async def run(backup_path):
    db = await get_db()
    try:
        identity = {"slug": "news-00001", "old_id": 2152}
        news = await db.news.find_one(identity)
        if not news:
            raise ValueError("Не найдена новость MODX 2152")
        sources = {"content": news["content"]}
        for index, module in enumerate(news["modules"]):
            if module["type"] == "text_block" and PARAGRAPH in module["data"]["content"]:
                sources[f"modules.{index}.data.content"] = module["data"]["content"]
        if len(sources) != 2:
            raise ValueError("Изменилась структура новости")

        changes = {}
        for field, html in sources.items():
            if html.count(AFTER) == 1 and BEFORE not in html:
                continue
            if html.count(BEFORE) != 1 or AFTER in html:
                raise ValueError(f"Изменился исходный абзац в {field}")
            changes[field] = html.replace(BEFORE, AFTER, 1)
        print("Полей к исправлению:", len(changes))
        if not changes or not backup_path:
            return
        with backup_path.open("x", encoding="utf-8") as backup:
            backup.write(dumps(news, ensure_ascii=False))
        changes["updated_at"] = datetime.now(timezone.utc).isoformat()
        # Match the complete module array so a concurrent reorder cannot redirect the edit.
        query = {**identity, "_id": news["_id"], "content": news["content"], "modules": news["modules"]}
        result = await db.news.update_one(query, {"$set": changes})
        if result.matched_count != 1:
            raise RuntimeError("Новость изменилась после проверки")
        await cache_service.invalidate_everywhere(db)
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply-with-backup", type=Path, metavar="NEW_FILE.json")
    asyncio.run(run(parser.parse_args().apply_with_backup))
