"""Применить проверенный пакет архивных модулей КВН; по умолчанию dry run."""
import argparse
import asyncio
import copy
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from bson import json_util


PAGE_FIELDS = frozenset({
    'image', 'poster', 'tags', 'facts', 'season_data.description', 'season_data.metadata',
    'season_data.jury', 'season_data.prev_season', 'season_data.next_season',
    'season_data.intro_html', 'season_data.season_number',
})
SEASON_FIELDS = frozenset({'description', 'metadata', 'jury', 'intro_html', 'number'})
SHA256 = re.compile(r'[0-9a-f]{64}\Z')


def digest_modules(modules):
    encoded = json.dumps(modules, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def validate_fields(fields, allowed):
    if not isinstance(fields, dict) or fields.keys() - allowed:
        raise ValueError('Пакет содержит неподдерживаемые поля документа')
    for change in fields.values():
        if (not isinstance(change, dict) or 'before' not in change or 'after' not in change
                or not isinstance(change.get('before_exists', True), bool)):
            raise ValueError('Для поля требуются before, after и необязательный before_exists')


def validate_package(package):
    if not isinstance(package, dict) or type(package.get('schema_version')) is not int or package['schema_version'] != 1:
        raise ValueError('Неподдерживаемая версия пакета архивных модулей')
    if not isinstance(package.get('database_name'), str) or not package['database_name'].strip():
        raise ValueError('Не указано имя целевой БД')
    items = package.get('items')
    if not isinstance(items, list) or not items:
        raise ValueError('Пакет не содержит страниц')
    seen = {'id': set(), 'full_path': set(), 'season_id': set()}
    for spec in items:
        if not isinstance(spec, dict):
            raise ValueError('Неверный формат страницы пакета')
        for field in ('id', 'full_path'):
            value = spec.get(field)
            if not isinstance(value, str) or not value.strip() or value in seen[field]:
                raise ValueError(f'Неоднозначный или пустой {field} в пакете')
            seen[field].add(value)
        for field in ('before_modules_sha256', 'after_modules_sha256'):
            if not isinstance(spec.get(field), str) or not SHA256.fullmatch(spec[field]):
                raise ValueError(f'Неверный SHA-256: {field}')
        modules = spec.get('modules')
        if not isinstance(modules, list):
            raise ValueError('modules должен быть массивом')
        module_ids = [m.get('id') if isinstance(m, dict) else None for m in modules]
        if (any(not isinstance(value, str) or not value.strip() for value in module_ids)
                or len(set(module_ids)) != len(module_ids)):
            raise ValueError('Модули должны иметь уникальные непустые id')
        if digest_modules(modules) != spec['after_modules_sha256']:
            raise ValueError(f'Новый хеш модулей не совпадает: {spec["full_path"]}')
        validate_fields(spec.get('page_fields', {}), PAGE_FIELDS)
        validate_fields(spec.get('season_fields', {}), SEASON_FIELDS)
        if spec.get('season_fields'):
            season_id = spec.get('season_id')
            if not isinstance(season_id, str) or not season_id.strip() or season_id in seen['season_id']:
                raise ValueError('Для полей сезона требуется уникальный season_id')
            seen['season_id'].add(season_id)


def field_value(doc, path):
    current = doc
    for part in path.split('.'):
        if not isinstance(current, dict) or part not in current:
            return False, None
        current = current[part]
    return True, current


def build_plan(pages, package, seasons=None):
    """Чистый план: сторонние изменения отклоняются, before/after допускают повтор."""
    validate_package(package)
    seasons = seasons or {}
    plan = []

    def add(collection, doc, identity, fields, module_spec=None):
        guards, after = {}, {}
        for path, change in fields.items():
            exists, current = field_value(doc, path)
            guards[path] = {'$eq': copy.deepcopy(current), '$exists': True} if exists else {'$exists': False}
            if exists and current == change['after']:
                continue
            if exists != change.get('before_exists', True) or (exists and current != change['before']):
                raise ValueError(f'Поле уже редактировали: {collection}/{identity["_id"]}/{path}')
            after[path] = copy.deepcopy(change['after'])
        if module_spec:
            modules = doc.get('modules')
            if not isinstance(modules, list):
                raise ValueError('Исходные modules отсутствуют или не являются массивом')
            current_hash = digest_modules(modules)
            guards['modules'] = {'$eq': copy.deepcopy(modules), '$exists': True}
            if current_hash != module_spec['after_modules_sha256']:
                if current_hash != module_spec['before_modules_sha256']:
                    raise ValueError(f'Исходный хеш модулей изменился: {identity["full_path"]}')
                after['modules'] = copy.deepcopy(module_spec['modules'])
        if after:
            plan.append({'collection': collection, 'identity': identity, 'guards': guards,
                         'after': after, 'original': copy.deepcopy(doc)})

    for spec in package['items']:
        page = pages.get(spec['id'])
        if page is None or str(page.get('_id')) != spec['id'] or page.get('full_path') != spec['full_path']:
            raise ValueError(f'Изменилась идентичность страницы {spec["full_path"]}')
        add('kvn', page, {'_id': page['_id'], 'full_path': spec['full_path']},
            spec.get('page_fields', {}), spec)
        if spec.get('season_fields'):
            season = seasons.get(spec['season_id'])
            expected = {'page_id': spec['id'], 'page_path': spec['full_path'].lstrip('/')}
            if (season is None or str(season.get('_id')) != spec['season_id']
                    or any(season.get(k) != v for k, v in expected.items())):
                raise ValueError(f'Изменилась идентичность сезона {spec["full_path"]}')
            add('seasons', season, {'_id': season['_id'], **expected}, spec['season_fields'])
    return plan


async def check_unique(db, collection, identity):
    from services.competitions import page_filter

    table = db[collection]
    if await table.count_documents(page_filter(str(identity['_id']))) != 1:
        raise RuntimeError(f'Неоднозначный id: {collection}/{identity["_id"]}')
    path_field = 'full_path' if collection == 'kvn' else 'page_path'
    if await table.count_documents({path_field: identity[path_field]}) != 1:
        raise RuntimeError(f'Неоднозначный путь: {collection}/{identity[path_field]}')
    if collection == 'seasons' and await table.count_documents({'page_id': identity['page_id']}) != 1:
        raise RuntimeError(f'Неоднозначная проекция сезона: {identity["page_id"]}')


async def apply_plan(db, plan, backup_path):
    """До первой записи проверить весь план и fsync новой резервной копии."""
    if not plan:
        return
    for item in plan:
        await check_unique(db, item['collection'], item['identity'])
        query = {**item['identity'], **item['guards']}
        if await db[item['collection']].find_one(query) is None:
            raise RuntimeError(f'Документ изменился до записи: {item["identity"]["_id"]}')
    snapshots = {}
    for item in plan:
        snapshots.setdefault(item['collection'], []).append(item['original'])
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    with backup_path.open('x', encoding='utf-8') as stream:
        stream.write(json_util.dumps({
            'repair': 'kvn_archive_modules', 'schema_version': 1, 'database_name': db.name,
            'created_at': datetime.now(timezone.utc).isoformat(),
            'changes': [{k: v for k, v in item.items() if k != 'original'} for item in plan],
            'collections': snapshots,
        }, ensure_ascii=False, indent=2) + '\n')
        stream.flush()
        os.fsync(stream.fileno())
    for item in plan:
        query = {**item['identity'], **item['guards']}
        result = await db[item['collection']].update_one(query, {'$set': item['after']})
        if result.matched_count != 1:
            raise RuntimeError(f'Документ изменился при записи: {item["identity"]["_id"]}; копия: {backup_path}')


async def run(package_path, backup_path=None, expected_db='humorpedia_unified'):
    from services.cache import cache_service
    from services.competitions import page_filter
    from utils.database import close_db, get_db

    package = json.loads(package_path.read_text(encoding='utf-8'))
    validate_package(package)
    if package['database_name'] != expected_db:
        raise ValueError(f'БД пакета {package["database_name"]}, ожидалась {expected_db}')
    db = await get_db()
    try:
        if db.name != expected_db:
            raise ValueError(f'Подключена БД {db.name}, ожидалась {expected_db}')
        pages, seasons = {}, {}
        for spec in package['items']:
            identity = {'_id': spec['id'], 'full_path': spec['full_path']}
            await check_unique(db, 'kvn', identity)
            pages[spec['id']] = await db['kvn'].find_one(page_filter(spec['id']))
            if spec.get('season_fields'):
                season_identity = {'_id': spec['season_id'], 'page_id': spec['id'],
                                   'page_path': spec['full_path'].lstrip('/')}
                await check_unique(db, 'seasons', season_identity)
                seasons[spec['season_id']] = await db['seasons'].find_one(page_filter(spec['season_id']))
        plan = build_plan(pages, package, seasons)
        summary = {'mode': 'apply' if backup_path else 'dry_run', 'database_name': db.name,
                   'documents': len(plan), 'fields': sum(len(p['after']) for p in plan),
                   'targets': [{'collection': p['collection'], 'id': str(p['identity']['_id']),
                                'fields': sorted(p['after'])} for p in plan]}
        if backup_path:
            try:
                await apply_plan(db, plan, backup_path)
            finally:
                # Повтор завершает сброс кэша и после прерванного предыдущего применения.
                await cache_service.invalidate_everywhere(db)
            summary['backup_path'] = str(backup_path) if plan else None
        print(json.dumps(summary, ensure_ascii=False))
        return summary
    finally:
        await close_db()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package', type=Path)
    parser.add_argument('--apply-with-backup', type=Path, metavar='NEW_FILE.json')
    parser.add_argument('--expected-db', default='humorpedia_unified')
    args = parser.parse_args()
    asyncio.run(run(args.package, args.apply_with_backup, args.expected_db))
