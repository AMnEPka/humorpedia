"""Добавить две ссылки на жюри Высшей лиги в действующие редакторские блоки КВН."""
import argparse
import asyncio
from datetime import datetime, timezone
from pathlib import Path

from bson.json_util import dumps

from services.cache import cache_service
from utils.database import close_db, get_db


TARGETS = (
    ('kvn/vl-kvn/vl-jury', 'Статистика жюри Высшей лиги КВН'),
    ('kvn/vl-kvn/referee-vysshaya-liga', 'Члены жюри Высшей лиги (архивная статья)'),
)
LINKS = '<ul>' + ''.join(f'<li><a href="/{path}">{title}</a></li>' for path, title in TARGETS) + '</ul>'
SOURCES = {'kvn': 'Структура лиг МС КВН', 'kvn/vl-kvn': 'Члены жюри Высшей лиги КВН'}


def edited_text(path, html):
    if LINKS in html and all(html.count(f'href="/{target}"') == 1 for target, _ in TARGETS):
        return html
    if any(target in html for target, _ in TARGETS):
        raise ValueError(f'Ссылки в разделе {path} уже изменены редактором')
    if path == 'kvn/vl-kvn' and html.strip() == '<p></p>':
        return LINKS
    anchor = '<li><a href="/kvn/vl-kvn">'
    if path == 'kvn' and html.count(anchor) == 1:
        end = html.index('</li>', html.index(anchor))
        return html[:end] + LINKS + html[end:]
    raise ValueError(f'Изменилась разметка материала {path}')


async def run(backup_path):
    db = await get_db()
    try:
        for target, _ in TARGETS:
            if not await db.kvn.find_one({'full_path': target, 'status': 'published'}, {'_id': 1}):
                raise ValueError(f'Не найдена опубликованная страница {target}')
        changes = []
        for path, title in SOURCES.items():
            doc = await db.kvn.find_one({'full_path': path, 'status': 'published'})
            if not doc:
                raise ValueError(f'Не найдена страница {path}')
            index, = [i for i, module in enumerate(doc['modules']) if module['type'] == 'text_block'
                      and module.get('visible') is not False and module['data'].get('title') == title]
            html = doc['modules'][index]['data']['content']
            updated = edited_text(path, html)
            if updated != html:
                changes.append((doc, index, updated))
        print('Страниц к изменению:', len(changes), [doc['full_path'] for doc, _, _ in changes])
        if not changes or not backup_path:
            return
        with backup_path.open('x', encoding='utf-8') as backup:
            backup.write(dumps([doc for doc, _, _ in changes], ensure_ascii=False))
        try:
            for doc, index, updated in changes:
                result = await db.kvn.update_one({'_id': doc['_id'], 'modules': doc['modules']}, {'$set': {
                    f'modules.{index}.data.content': updated, 'updated_at': datetime.now(timezone.utc).isoformat(),
                }})
                if result.matched_count != 1:
                    raise RuntimeError(f'Страница изменилась при записи: {doc["full_path"]}')
        finally:
            await cache_service.invalidate_everywhere(db)
    finally:
        await close_db()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply-with-backup', type=Path, metavar='NEW_FILE.json')
    asyncio.run(run(parser.parse_args().apply_with_backup))
