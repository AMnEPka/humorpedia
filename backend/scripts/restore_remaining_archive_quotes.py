"""Точечно восстановить три архивные цитаты, сохранив другие поля пяти документов."""
import argparse
import asyncio
import copy
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path


QUOTE = re.compile(r'<blockquote\b[^>]*>[\s\S]*?</blockquote\s*>', re.I)
TARGETS = {
    1545: ('68829063-3db1-4c43-a6fe-f6926166a963', 'pl-2003', '173b1253-1a5b-587b-abff-cfb3380ce058', 'b1a9f9f9-81fa-4b38-bed9-d1f12046f89a'),
    1583: ('ff9379f6-1860-4a18-8056-5248389f4f3f', 'ml-2024', 'b177064b-86cd-523f-921c-3a5defb3b1c3', 'd6e67070-a909-4e2a-b906-256850995cd6'),
    1273: ('2daa310f-cd45-46b7-9cdd-98ca4989116c', 'long-island', None, 'e184f58d-921d-4881-9338-48732962fe85'),
}
PL_INTRO_SHA = '03436d7e10a28ce6468b7e58e3bea9974791e55adf074a219e6ff1110ad1208d'
PL_QUOTE_SHA = '3cc8494c63a80ddaff2c6b28398fe8df08a9e9167ba9717cb942401b5614284a'
ML_SECTION_SHA = 'd619ac1268a97a7f78c38df977a44c8766509a05a3fe21fbc3693159df4190e5'
LONG_BEFORE_SHA = '76b40f52e71c2606f5778959a8c5d019f8b2965f7279ccf69301c2dd5e305f0f'
LONG_ARCHIVE_SHA = '84be6507527219ceaf204a77c75a3c1af30da3792f4467fbc063c00316680763'
ATTRIBUTION = 'Примечательно, что перед объявлением финальных оценок Александр Масляков-младший заявил:'
SECTION_TITLE = 'О переносе игр 1/8 финала'


def digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def one_quote(html):
    found = list(QUOTE.finditer(html))
    if len(found) != 1:
        raise ValueError('Ожидалась ровно одна цитата в подтверждённом модуле')
    return found[0]


def module(doc, module_id):
    found = [(i, m) for i, m in enumerate(doc.get('modules') or []) if m.get('id') == module_id]
    if len(found) != 1 or found[0][1].get('type') != 'text_block':
        raise ValueError(f'Изменился исходный модуль {module_id}')
    return found[0]


def build_plan(pages, seasons, archive_quote):
    """Чистый план: допускает до/после отдельно для каждого поля и частичный повтор."""
    if digest(archive_quote) != LONG_ARCHIVE_SHA:
        raise ValueError('Изменился подтверждённый MODX-текст «Лонг-Айленда»')
    plan = []

    def add(collection, doc, identity, path, before, after, extra_guard=None):
        if before != after:
            plan.append({'collection': collection, 'identity': identity, 'path': path,
                         'before': copy.deepcopy(before), 'after': copy.deepcopy(after),
                         'guards': copy.deepcopy(extra_guard or {}), 'original': copy.deepcopy(doc)})

    for rid, (page_id, slug, season_id, module_id) in TARGETS.items():
        page = pages[rid]
        identity = {'_id': page_id, 'old_id': rid, 'slug': slug}
        if any(page.get(k) != v for k, v in identity.items()):
            raise ValueError(f'Изменилась идентичность страницы {rid}')
        index, source_module = module(page, module_id)
        content = source_module['data']['content']
        match = one_quote(content)
        quote = match.group(0)
        guard = {f'modules.{index}.id': module_id, f'modules.{index}.type': 'text_block'}
        if rid == 1273:
            if source_module['data'].get('title') != 'История команды' or source_module.get('visible') is False:
                raise ValueError('Изменился заголовок истории «Лонг-Айленда»')
            if quote != archive_quote and digest(quote) != LONG_BEFORE_SHA:
                raise ValueError('Цитату «Лонг-Айленда» уже редактировали')
            updated = content[:match.start()] + archive_quote + content[match.end():]
            add('teams', page, identity, f'modules.{index}.data.content', content, updated, guard)
            continue

        season = seasons[rid]
        season_identity = {'_id': season_id, 'slug': slug}
        if any(season.get(k) != v for k, v in season_identity.items()):
            raise ValueError(f'Изменилась идентичность канонического сезона {rid}')
        guard[f'modules.{index}.data.content'] = content
        if rid == 1545:
            if digest(quote) != PL_QUOTE_SHA or content.count(ATTRIBUTION) != 1:
                raise ValueError('Изменился архивный блок Премьер-лиги 2003')
            suffix = f'<p>{ATTRIBUTION}</p> {quote}'
            for collection, doc, base, prefix, extra in (
                ('seasons', season, season_identity, '', {}),
                ('kvn', page, identity, 'season_data.', guard),
            ):
                before = (doc['season_data'] if prefix else doc)['intro_html']
                baseline = before[:-len(suffix)] if before.endswith(suffix) else before
                if digest(baseline) != PL_INTRO_SHA:
                    raise ValueError(f'Изменился вводный текст ПЛ-2003: {collection}')
                add(collection, doc, base, prefix + 'intro_html', before, baseline + suffix, extra)
        else:
            fragment = re.search(r'<p>23 марта[\s\S]*?</blockquote\s*>', content, re.I)
            if not fragment or digest(fragment.group(0)) != ML_SECTION_SHA:
                raise ValueError('Изменились сообщение 23 марта и цитата МЛ-2024')
            section = {'title': SECTION_TITLE, 'html': fragment.group(0)}
            for collection, doc, base, prefix, extra in (
                ('seasons', season, season_identity, '', {}),
                ('kvn', page, identity, 'season_data.', guard),
            ):
                before = (doc['season_data'] if prefix else doc)['extra_sections']
                if not isinstance(before, list):
                    raise ValueError('Изменился формат дополнительных разделов МЛ-2024')
                found = [s for s in before if isinstance(s, dict) and s.get('title') == SECTION_TITLE]
                if found and (len(found) != 1 or found[0] != section):
                    raise ValueError('Раздел о переносе игр уже редактировали')
                if not found:
                    if any(quote in str(s) or 'interkvn/2505' in str(s) for s in before):
                        raise ValueError('Архивное сообщение уже присутствует в другом разделе')
                    add(collection, doc, base, prefix + 'extra_sections', before, [*before, section], extra)
    return plan


async def apply_plan(db, plan, backup_path):
    """До первой записи проверить все CAS guards и fsync постоянной резервной копии."""
    if not plan:
        return
    for item in plan:
        query = {**item['identity'], **item['guards'], item['path']: item['before']}
        if await db[item['collection']].find_one(query) is None:
            raise RuntimeError(f'Документ изменился до записи: {item["identity"]["_id"]}')
    from bson import json_util
    snapshots = {}
    for item in plan:
        snapshots.setdefault(item['collection'], {})[item['identity']['_id']] = item['original']
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    with backup_path.open('x', encoding='utf-8') as stream:
        stream.write(json_util.dumps({'repair': 'remaining_archive_quotes', 'version': 1,
                                     'created_at': datetime.now(timezone.utc).isoformat(),
                                     'changes': [{k: v for k, v in item.items() if k != 'original'} for item in plan],
                                     'collections': {c: list(d.values()) for c, d in snapshots.items()}},
                                    ensure_ascii=False, indent=2) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    for item in plan:
        query = {**item['identity'], **item['guards'], item['path']: item['before']}
        result = await db[item['collection']].update_one(query, {'$set': {item['path']: item['after']}})
        if result.matched_count != 1:
            raise RuntimeError(f'Документ изменился при записи: {item["identity"]["_id"]}; копия: {backup_path}')


async def run(sql_path, backup_path, expected_db='humorpedia_unified'):
    from services.cache import cache_service
    from services.modx_dump import load_modx_site
    from utils.database import close_db, get_db
    db = await get_db()
    try:
        if db.name != expected_db:
            raise ValueError(f'Подключена БД {db.name}, ожидалась {expected_db}')
        site = load_modx_site(str(sql_path))
        history = [s for s in site.migx_sections(1273) if s.get('title') == 'История команды']
        if len(history) != 1:
            raise ValueError('История MODX 1273 не найдена однозначно')
        archive_quote = one_quote(history[0]['content']).group(0)
        pages, seasons = {}, {}
        for rid, (page_id, slug, season_id, _) in TARGETS.items():
            pages[rid] = await db['teams' if rid == 1273 else 'kvn'].find_one({'_id': page_id})
            if pages[rid] is None:
                raise ValueError(f'Не найдена страница {rid}')
            if season_id:
                seasons[rid] = await db.seasons.find_one({'_id': season_id})
                if seasons[rid] is None:
                    raise ValueError(f'Не найден сезон {slug}')
        plan = build_plan(pages, seasons, archive_quote)
        summary = {'documents': len(plan), 'fields': len(plan), 'mode': 'apply' if backup_path else 'dry_run',
                   'targets': [{'collection': p['collection'], 'id': p['identity']['_id'], 'field': p['path']} for p in plan]}
        if backup_path:
            try:
                await apply_plan(db, plan, backup_path)
            finally:
                # Also on replay: finish cache invalidation after any interrupted previous run.
                await cache_service.invalidate_everywhere(db)
            summary['backup_path'] = str(backup_path) if plan else None
        print(json.dumps(summary, ensure_ascii=False))
    finally:
        await close_db()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sql', type=Path, default=Path('/app/backups/idemsku8_modx2.sql'))
    parser.add_argument('--apply-with-backup', type=Path, metavar='NEW_FILE.json')
    parser.add_argument('--expected-db', default='humorpedia_unified', help='Проверить имя БД, выбранной окружением')
    args = parser.parse_args()
    asyncio.run(run(args.sql, args.apply_with_backup, args.expected_db))
