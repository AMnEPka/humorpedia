"""Объединение двух карточек иркутского «Кино» после исправления протоколов 2017 года."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path

from bson import json_util

from services.cache import cache_service
from utils.database import close_db, get_db


TEAM = "21bde569-8b5e-4f89-ade2-78604b689f2c"
DUPLICATE = "d3a0f1e0-3430-4102-bbf8-106a8a09e9a2"
OLD_NAME = "Кино БГУ"
URLS = ["/kvn/teams/kino-bgu", "/kvn/team/kino-bgu.html", "/team/kino-bgu.html"]
INTRO_ID = "bbefbfa2-b200-43d1-b688-bd96e3fe11a6"
OLD_INTRO = "<p>Кино (Иркутск) - ...</p>"
INTRO = ("<p>«Кино» — команда КВН Байкальского государственного университета из Иркутска. "
         "В 2017 году играла в Премьер-лиге и Первой лиге. "
         "В четвертьфинале Первой лиги выступала под названием «Кино БГУ».</p>")


def check_duplicate(team):
    # Редакционные поля, связи и модули сверены перед объединением.
    fields = {key: value for key, value in team.items() if key not in ("views", "created_at", "updated_at")}
    encoded = json.dumps(fields, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    if hashlib.sha256(encoded).hexdigest() != "9362f44b1f9925e2128db4269268d3748b22fc5466debaa8956d0e85d75aed3d":
        raise ValueError("Дубль изменился с момента сверки, требуется проверить его новые данные")


async def check_links(db):
    for collection, fields in {
        "seasons": ["teams.team_id", "teams.slug", "winners.team_id", "stages.games.results.team_id", "stages.games.results.slug"],
        "kvn": ["season_data.all_teams.slug", "season_data.winners.slug", "season_data.stages.games.teams.team_slug"],
        "participations": ["team_id", "slug"], "memberships": ["team_id"], "people": ["team_ids"],
        "shows": ["team_ids"], "teams": ["related_team_ids"], "show_appearances": ["team_id"],
        "articles": ["related_team_ids"], "news": ["related_team_ids"], "quizzes": ["team_ids"],
        "rating_votes": ["entity_id"], "comments": ["content_id", "entity_id"],
    }.items():
        query = {"$or": [{field: {"$in": [DUPLICATE, "kino-bgu"]}} for field in fields]}
        if await db[collection].find_one(query, {"_id": 1}):
            raise ValueError(f"На прежнюю карточку ещё есть ссылка в {collection}")
    if await db.cities.find_one({"slug": {"$ne": "minsk"}, "related_team_ids": DUPLICATE}):
        raise ValueError("Найдена непроверенная связь дубля с городом")
    if not await db.cities.find_one({"slug": "irkutsk", "related_team_ids": TEAM}):
        raise ValueError("Отсутствует карточка команды в Иркутске")
    if await db.teams.find_one({"_id": {"$ne": TEAM}, "old_urls": {"$in": URLS}}):
        raise ValueError("Старый адрес уже принадлежит другой карточке")


async def merge(db, backup, apply):
    team = await db.teams.find_one({"_id": TEAM, "slug": "kino", "facts.Город": "Иркутск"})
    duplicate = await db.teams.find_one({"_id": DUPLICATE})
    if not team or await db.teams.find_one({"slug": "kino-bgu", "_id": {"$ne": DUPLICATE}}):
        raise ValueError("Идентичность иркутских команд изменилась")
    intro = next(m for m in team["modules"] if m["id"] == INTRO_ID)["data"]["content"]
    if intro not in (OLD_INTRO, INTRO):
        raise ValueError("Вводный текст «Кино» был отредактирован")
    await check_links(db)
    minsk = await db.cities.find_one({"slug": "minsk", "related_team_ids": DUPLICATE})
    rating = await db.rating_baselines.find_one({"entity_id": DUPLICATE})
    if rating and (rating["count"] or rating["sum"] or rating.get("legacy_average") is not None):
        raise ValueError("Нужно перенести непустой рейтинг команды")
    complete = (OLD_NAME in team.get("aliases", []) and OLD_NAME in team.get("tags", [])
                and all(url in team.get("old_urls", []) for url in URLS) and intro == INTRO)
    if not duplicate and not minsk and not rating and complete:
        if apply:
            await cache_service.invalidate_everywhere(db)
        return "Карточки уже объединены"
    if duplicate:
        check_duplicate(duplicate)
    if not duplicate and not backup.is_file():
        raise ValueError("Дубль уже отсутствует, для продолжения нужна исходная копия")
    if duplicate and any(url in team.get("old_urls", []) for url in URLS):
        raise ValueError("Прежние адреса уже зарегистрированы при существующем дубле")
    if not apply:
        return "Подготовлено объединение карточек и перенос трёх адресов"
    if not backup.exists():
        backup.parent.mkdir(parents=True, exist_ok=True)
        with backup.open("x", encoding="utf-8") as stream:
            stream.write(json_util.dumps({"team": team, "duplicate": duplicate, "minsk": minsk, "rating": rating},
                                         ensure_ascii=False, indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    saved = json_util.loads(backup.read_text(encoding="utf-8"))
    check_duplicate(saved["duplicate"])
    if saved["team"]["_id"] != TEAM or (duplicate and duplicate != saved["duplicate"]):
        raise ValueError("Копия не соответствует текущим карточкам")
    # Каждая операция допускает повторный запуск с той же копией после прерывания.
    try:
        if duplicate:
            result = await db.teams.delete_one({"_id": DUPLICATE, "$expr": {"$eq": ["$$ROOT", {"$literal": duplicate}]}})
            if result.deleted_count != 1:
                raise ValueError("Карточка дубля изменилась во время объединения")
        if not complete:
            result = await db.teams.update_one(
                {"_id": TEAM, "old_urls": {"$nin": URLS},
                 "modules": {"$elemMatch": {"id": INTRO_ID, "data.content": intro}}},
                {"$addToSet": {"aliases": OLD_NAME, "tags": OLD_NAME, "old_urls": {"$each": URLS}},
                 "$inc": {"views": saved["duplicate"].get("views", 0)}, "$set": {"modules.$.data.content": INTRO}},
            )
            if result.matched_count != 1:
                raise ValueError("Поля основной карточки изменились во время объединения")
        if minsk:
            await db.cities.update_one({"_id": minsk["_id"]}, {"$pull": {"related_team_ids": DUPLICATE}})
        if rating:
            result = await db.rating_baselines.delete_one(rating)
            if not result.deleted_count:
                raise ValueError("Рейтинг изменился во время объединения")
    finally:
        await cache_service.invalidate_everywhere(db)
    return "Объединены карточки и сохранены адреса «Кино БГУ»"


async def main(args):
    try:
        print(await merge(await get_db(), args.backup, args.apply))
    finally:
        await close_db()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args()))
