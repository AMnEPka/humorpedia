"""Dry-run/apply/exact rollback for the three local legacy special pages.

The portable package is prepared by scripts/prepare-legacy-special.py. No source
code is evaluated. The private journal is written before the first DB mutation.
"""
import argparse
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bson import json_util
from services.cache import cache_service
from services.legacy_special_archives import parse_episode_archive, parse_ultimate_collection
from services.legacy_special_migration import digest, remap_collection, with_archive_module
from services.link_resolver import load_old_id_urls
from services.modx_content import LinkMapper
from services.modx_dump import load_modx_site
from routes.redirects import _try_pattern_redirect
from utils.database import get_db, close_db


def bson_digest(value):
    return hashlib.sha256(json_util.dumps(value, sort_keys=True).encode()).hexdigest()


def read_package(path):
    package = json.loads(Path(path).read_bytes())
    hashes = {name: hashlib.sha256(text.encode()).hexdigest() for name, text in package['chunks'].items()}
    if package.get('format') != 1 or hashes != package['chunk_hashes'] or digest(hashes) != package['source_hash']:
        raise ValueError('Source package integrity check failed')
    return package


async def prepare(db, package, dump):
    site = load_modx_site(dump, keep_content_for=lambda resource: False)
    urls = await load_old_id_urls(db)
    mapper = LinkMapper(site, _try_pattern_redirect, urls)
    cards = remap_collection(parse_ultimate_collection(package['chunks']), mapper)
    card_count = sum(len(group['cards']) for tab in cards['tabs'] for group in tab['groups'])
    parsed = {key: parse_episode_archive(package['chunks'], key) for key in ('gromkiy-vopros', 'kontakty')}
    if card_count != 330 or len(parsed['gromkiy-vopros']) != 100 or len(parsed['kontakty']) != 93:
        raise ValueError('Unexpected source scope: expected 330 cards / 100+93 episode records')
    stamp = datetime.now(timezone.utc).isoformat()
    missing_media, unlinked_cards = set(), 0
    for tab in cards['tabs']:
        for group in tab['groups']:
            for card in group['cards']:
                if not card.get('url'):
                    unlinked_cards += 1
                image = card.get('image') or ''
                if image.startswith('/media/imported/') and not Path('/app' + image).is_file():
                    missing_media.add(image)
    episodes, unchanged = [], 0
    for key, rows in parsed.items():
        for source in rows:
            row = deepcopy(source)
            row['archive_key'] = key
            if row.get('guest_url'):
                row['guest_url'] = mapper.map(row['guest_url'])
            row['legacy_package_hash'] = package['source_hash']
            row['import_hash'] = digest(row)
            existing = await db.show_episodes.find_one({'_id': row['_id']})
            if existing:
                if existing.get('import_hash') != row['import_hash']:
                    raise ValueError('Legacy episode source conflict: ' + row['_id'])
                unchanged += 1
                continue
            row.update(status='published', revision=1, created_at=stamp, updated_at=stamp)
            episodes.append(row)
    pages = []
    targets = [('kvn', 1509, 'ultimate'), ('shows', 1682, 'gromkiy-vopros'), ('shows', 1714, 'kontakty')]
    for collection, old_id, key in targets:
        documents = await db[collection].find({'old_id': old_id}).limit(2).to_list(2)
        if len(documents) != 1:
            raise ValueError('Target page is missing or ambiguous: ' + str(old_id))
        before = documents[0]
        after = with_archive_module(before, key, cards if key == 'ultimate' else None)
        if before['modules'] != after['modules']:
            pages.append({'collection': collection, 'id': before['_id'], 'before': before,
                          'after_modules': after['modules'], 'after_updated_at': stamp})
    return {'format': 1, 'db_name': db.name, 'source_hash': package['source_hash'],
            'created_at': stamp, 'pages': pages, 'episodes': episodes,
            'summary': {'new_episodes': len(episodes), 'unchanged_episodes': unchanged,
                        'changed_pages': len(pages), 'cards': card_count,
                        'questions': sum(len(x['questions']) for rows in parsed.values() for x in rows),
                        'missing_media': sorted(missing_media), 'unlinked_cards': unlinked_cards}}


async def apply(db, plan, journal):
    if Path(journal).exists():
        raise ValueError('Journal already exists; use rollback or a fresh journal path')
    for row in plan['pages']:
        current = await db[row['collection']].find_one({'_id': row['id']})
        if not current or current.get('modules') != row['before'].get('modules') or current.get('updated_at') != row['before'].get('updated_at'):
            raise ValueError('Target changed after dry-run')
    for row in plan['episodes']:
        if await db.show_episodes.find_one({'_id': row['_id']}):
            raise ValueError('Episode appeared after dry-run')
    destination = Path(journal)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open('x', encoding='utf-8') as handle:
        handle.write(json_util.dumps(plan, ensure_ascii=False, indent=2) + '\n')
        handle.flush()
        os.fsync(handle.fileno())
    for row in plan['episodes']:
        await db.show_episodes.insert_one(row)
    for row in plan['pages']:
        result = await db[row['collection']].update_one(
            {'_id': row['id'], 'modules': row['before'].get('modules'), 'updated_at': row['before'].get('updated_at')},
            {'$set': {'modules': row['after_modules'], 'updated_at': row['after_updated_at']}})
        if result.matched_count != 1:
            raise ValueError('Concurrent page change; recover using the saved journal')
    await cache_service.invalidate_everywhere(db)


async def rollback(db, plan):
    if plan.get('format') != 1 or plan['db_name'] != db.name:
        raise ValueError('Rollback journal database mismatch')
    page_operations, episode_operations = [], []
    for row in plan['pages']:
        current = await db[row['collection']].find_one({'_id': row['id']})
        if current and current.get('modules') == row['before'].get('modules') and current.get('updated_at') == row['before'].get('updated_at'):
            continue
        if not current or current.get('modules') != row['after_modules'] or current.get('updated_at') != row['after_updated_at']:
            raise ValueError('Edited page blocks rollback; nothing was removed')
        page_operations.append(row)
    for row in plan['episodes']:
        current = await db.show_episodes.find_one({'_id': row['_id']})
        if current is None:
            continue
        if bson_digest(current) != bson_digest(row):
            raise ValueError('Edited episode blocks rollback; nothing was removed')
        episode_operations.append(row)
    for row in page_operations:
        restore = {'$set': {'modules': row['before']['modules']}}
        if 'updated_at' in row['before']:
            restore['$set']['updated_at'] = row['before']['updated_at']
        else:
            restore['$unset'] = {'updated_at': ''}
        result = await db[row['collection']].update_one(
            {'_id': row['id'], 'modules': row['after_modules'], 'updated_at': row['after_updated_at']}, restore)
        if result.matched_count != 1:
            raise ValueError('Concurrent edit blocks page rollback')
    for row in episode_operations:
        if (await db.show_episodes.delete_one(row)).deleted_count != 1:
            raise ValueError('Concurrent edit blocks episode rollback')
    await cache_service.invalidate_everywhere(db)
    return {'restored_pages': len(page_operations), 'removed_episodes': len(episode_operations)}


async def main(args):
    db = await get_db()
    try:
        if os.environ.get('ENVIRONMENT') == 'production' or db.name != 'humorpedia':
            raise ValueError('This migration is restricted to the modern local humorpedia database')
        if args.rollback:
            result = await rollback(db, json_util.loads(Path(args.rollback).read_text(encoding='utf-8')))
            print(json.dumps({'status': 'rolled_back', **result}))
            return
        if not args.package:
            raise ValueError('--package is required')
        plan = await prepare(db, read_package(args.package), args.dump)
        if args.apply and (plan['pages'] or plan['episodes']):
            if not args.journal:
                raise ValueError('--journal is required before applying')
            await apply(db, plan, args.journal)
        print(json.dumps({'status': 'applied' if args.apply else 'dry_run', **plan['summary']}, ensure_ascii=False))
    finally:
        await close_db()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package')
    parser.add_argument('--dump', default='/app/backups/idemsku8_modx2.sql')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--journal')
    parser.add_argument('--rollback')
    asyncio.run(main(parser.parse_args()))
