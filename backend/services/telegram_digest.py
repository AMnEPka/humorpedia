"""A frozen ЖАБА digest and independently approved, verifiable child imports."""
from copy import deepcopy
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException

from services import telegram_editorial as editor

LIMIT = 60


def _imports():
    from services import editorial_imports
    return editorial_imports


def child_id(url, show):
    return _imports().digest(['telegram-digest-v1', url, show])


def news_id(item):
    return str(uuid5(NAMESPACE_URL, 'telegram-digest-v1:' + item['_id']))


def require_editable(item):
    if item.get('telegram_digest_parent') is True:
        raise HTTPException(409, 'Дайджест разделён на отдельные карточки. Работайте с карточкой нужного шоу.')


async def parent_for_url(db, url):
    return await db.editorial_imports.find_one({'telegram_digest_parent': True, 'source.url': url})


async def member(db, item):
    """Metadata is not sufficient: check the authoritative frozen parent manifest."""
    link = item.get('telegram_digest')
    if link is None:
        return None
    editor._require(isinstance(link, dict), 'Некорректная карточка дайджеста.', 409)
    parent = await db.editorial_imports.find_one({'_id': link.get('parent'), 'telegram_digest_parent': True})
    editor._require(parent is not None and parent.get('status') == 'digest'
                    and parent.get('source_id') == item.get('source_id') == 'zhaba'
                    and parent.get('kind') == item.get('kind') == 'news'
                    and parent.get('source') == item.get('source') and item.get('target_id') is None
                    and item.get('telegram_draft') is True
                    and item.get('source_hash') == parent.get('source_hash')
                    and item.get('telegram_original') == parent.get('telegram_original'),
                    'Дочерняя карточка не соответствует дайджесту.', 409)
    entries = parent.get('telegram_digest_items') or []
    entry = next((entry for entry in entries if entry['id'] == item['_id']), None)
    editor._require(entry is not None and link == {'parent': parent['_id'], 'show': entry['show']}
                    and item['_id'] == child_id(parent['source']['url'], entry['show']),
                    'Карточка отсутствует в исходном дайджесте.', 409)
    return parent


async def allow_source(db, item):
    if item.get('source_id') != 'zhaba' and item.get('telegram_digest') is None:
        return None
    parent = await member(db, item)
    if parent is None:
        editor._require(await parent_for_url(db, editor.canonical_url(item['source']['url'])) is None,
                        'Этот источник уже разделён на карточки шоу.', 409)
    return parent


async def sibling(db, item, row, parent):
    if parent is None:
        return False
    identity = row.get('editorial_import_id')
    if identity == item['_id'] or not any(e['id'] == identity for e in parent['telegram_digest_items']):
        return False
    other = await db.editorial_imports.find_one({'_id': identity})
    if other is None or row.get('_id') != news_id(other):
        return False
    try:
        verified = await member(db, other)
    except HTTPException:
        return False
    return (verified is not None and verified['_id'] == parent['_id']
            and row.get('editorial_import_revision') == other.get('revision')
            and row.get('import_source_url') == parent['source']['url'])


def validate(item, entries):
    editor._identity(item)
    editor._require(item['source_id'] == 'zhaba', 'Дайджесты поддерживаются только для ЖАБЫ.')
    editor._require(isinstance(entries, list) and 1 <= len(entries) <= LIMIT, 'Нужно от 1 до 60 карточек шоу.')
    result, seen = [], set()
    url = editor.canonical_url(item['source']['url'])
    for value in entries:
        editor._require(isinstance(value, dict) and set(value) == {'show', 'title', 'body'}, 'Некорректная карточка шоу.')
        show = editor._text(value['show'], 'title')
        key = _imports().name_key(show)
        editor._require(bool(key) and key not in seen, 'Для каждого шоу нужна ровно одна карточка.')
        seen.add(key)
        title, body = editor._validate_text(item, value['title'], value['body'])
        result.append({'id': child_id(url, key), 'show': key, 'name': show, 'title': title, 'body': body})
    return result


async def resume(db, parent, actor):
    """Only insert missing children; never overwrite a web edit, rejection or publication."""
    editor._require(parent.get('telegram_digest_parent') is True and parent.get('status') == 'digest',
                    'Не найден исходный дайджест.', 409)
    people, shows = await _imports().catalog(db)
    for entry in parent['telegram_digest_items']:
        payload = deepcopy(parent['payload'])
        payload.update(title=entry['title'], content=editor._html(entry['body']), excerpt='',
                       slug='zhaba-digest-' + entry['id'], full_name='', bio={})
        payload.update(_imports().match_entities(entry['title'] + ' ' + entry['body'], [entry['name']], people, shows))
        marker = {'parent': parent['_id'], 'show': entry['show']}
        child = {'_id': entry['id'], 'source_id': 'zhaba', 'source_hash': parent['source_hash'], 'kind': 'news',
                 'source': deepcopy(parent['source']), 'payload': payload, 'status': 'pending', 'revision': 2,
                 'created_at': parent['created_at'], 'updated_at': _imports().now_iso(), 'created_by': actor,
                 'target_id': None, 'target_title': None, 'base_updated_at': None, 'matches': [],
                 'warnings': deepcopy(parent.get('warnings') or []), 'telegram_draft': True,
                 'telegram_original': deepcopy(parent['telegram_original']), 'telegram_digest': marker,
                 'audit': [{'action': 'telegram_digest_created', 'actor': actor, 'at': _imports().now_iso()}]}
        await db.editorial_imports.update_one({'_id': child['_id']}, {'$setOnInsert': child}, upsert=True)
        existing = await db.editorial_imports.find_one({'_id': child['_id']})
        editor._require(existing is not None and existing.get('telegram_digest') == marker,
                        'Идентификатор карточки занят другим материалом.', 409)
        await member(db, existing)
    await db.editorial_imports.update_one({'_id': parent['_id'], 'telegram_digest_parent': True},
        {'$set': {'telegram_digest_complete': True, 'updated_at': _imports().now_iso()}})
    return len(parent['telegram_digest_items'])


async def save(db, item, entries, actor):
    from pymongo import ReturnDocument
    from pymongo.errors import DuplicateKeyError
    require_editable(item)
    entries = validate(item, entries)
    editor._version(item, 1, actor)
    editor._require(item.get('status') == 'pending' and item.get('telegram_draft') is not True
                    and 'telegram_original' not in item, 'Исходный материал уже изменён редактором.', 409)
    # Raw versions never compete for this identity. Only the selected frozen
    # parent reserves the canonical URL; MongoDB arbitrates concurrent freezes.
    await db.editorial_imports.create_index([('source.url', 1)], unique=True,
        name='telegram_digest_parent_url_v1', partialFilterExpression={'telegram_digest_parent': True})
    try:
        await editor._unused_source(db, item)
    except HTTPException as exc:
        # Another version may have won while this writer was preparing.
        existing = await parent_for_url(db, editor.canonical_url(item['source']['url']))
        if exc.status_code == 409 and existing is not None and existing['_id'] != item['_id']:
            return None
        raise
    await _imports().ensure_not_partially_published(db, item)
    # Freeze this leased version only, with the same CAS boundary as web edits.
    condition = {'_id': item['_id'], 'status': 'pending', 'revision': 1, 'kind': 'news', 'source_id': 'zhaba',
                 'source': item['source'], 'target_id': None, 'payload': item['payload'],
                 'telegram_draft': {'$ne': True}, 'telegram_original': {'$exists': False},
                 'telegram_digest_parent': {'$ne': True}}
    timestamp = _imports().now_iso()
    fields = {'status': 'digest', 'telegram_digest_parent': True, 'telegram_digest_complete': False,
              'telegram_digest_items': entries, 'updated_at': timestamp,
              'telegram_original': {key: deepcopy(item['payload'].get(key, '')) for key in ('title', 'content', 'excerpt')}}
    try:
        parent = await db.editorial_imports.find_one_and_update(condition,
            {'$set': fields, '$inc': {'revision': 1}, '$push': {'audit': {
                'action': 'telegram_digest_split', 'actor': actor, 'at': timestamp}}},
            return_document=ReturnDocument.AFTER)
    except DuplicateKeyError:
        parent = await parent_for_url(db, editor.canonical_url(item['source']['url']))
        if parent is None:
            raise
    if parent is None:
        parent = await parent_for_url(db, editor.canonical_url(item['source']['url']))
    editor._require(parent is not None, 'Исходный материал изменён другим редактором.', 409)
    if parent['_id'] != item['_id']:
        return None
    return await resume(db, parent, actor)
