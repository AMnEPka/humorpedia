"""Shared, expiring ownership of Telegram news drafts for every editor transport."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import re
import secrets

from fastapi import HTTPException

TTL = timedelta(minutes=60)
STATUSES = ('pending', 'conflict', 'publishing')
TOKEN = re.compile(r'[a-f0-9]{24}\Z')


def _after():
    from pymongo import ReturnDocument
    return ReturnDocument.AFTER


def now():
    return datetime.now(timezone.utc)


def managed(item):
    return item.get('kind') == 'news' and item.get('telegram_draft') is True


def active(item):
    claim = item.get('review_claim')
    if not managed(item) or item.get('status') not in STATUSES or not isinstance(claim, dict):
        return None
    if not all(isinstance(claim.get(key), str) and claim[key] for key in ('actor', 'name', 'until', 'id')) or not TOKEN.fullmatch(claim['id']):
        return None
    try:
        until = datetime.fromisoformat(claim['until'])
        if until.tzinfo is None or until <= now():
            return None
    except (ValueError, TypeError):
        return None
    return {key: claim[key] for key in ('actor', 'name', 'until', 'id')}


def present(item, actor):
    result = deepcopy(item)
    if managed(item):
        holder = active(item)
        result.update(review_claim=holder, review_mine=bool(holder and holder['actor'] == actor))
        result.pop('lease_token', None)
    return result


def fence(item, actor, *, claim_id=None):
    if not managed(item):
        return {}
    holder = item.get('review_claim') or {}
    return {'kind': 'news', 'telegram_draft': True, 'review_claim.actor': actor,
            'review_claim.id': claim_id if claim_id is not None else holder.get('id'),
            'review_claim.until': {'$gt': now().isoformat()}}


def guard(item, actor, *, claim_id=None):
    if not managed(item):
        return {}
    holder = active(item)
    if holder is None:
        raise HTTPException(409, 'Сначала возьмите карточку в работу.')
    if holder['actor'] != actor:
        raise HTTPException(409, 'Карточку редактирует ' + holder['name'] + '.')
    if claim_id is not None and holder['id'] != claim_id:
        raise HTTPException(409, 'Карточка взята в работу заново. Обновите её.')
    return fence(item, actor, claim_id=claim_id)


def renewal(item):
    return {'review_claim.until': (now() + TTL).isoformat()} if managed(item) else {}


async def _item(db, item_id, revision, actor):
    if not isinstance(actor, str) or not actor.strip() or any(ord(c) < 32 for c in actor):
        raise HTTPException(422, 'Не указан редактор.')
    if type(revision) is not int or revision < 1:
        raise HTTPException(422, 'Некорректная ревизия.')
    item = await db.editorial_imports.find_one({'_id': item_id})
    if item is None:
        raise HTTPException(404, 'Материал не найден.')
    if not managed(item):
        raise HTTPException(422, 'Взятие в работу доступно только для черновиков Telegram.')
    if item.get('revision') != revision:
        raise HTTPException(409, 'Карточка изменилась. Обновите её.')
    return item


def _saved(item):
    if item is None:
        raise HTTPException(409, 'Карточку уже взяли или изменили. Обновите её.')
    return item


async def claim(db, item_id, revision, actor):
    item = await _item(db, item_id, revision, actor)
    if item.get('status') not in STATUSES:
        raise HTTPException(409, 'Работа с этой карточкой уже завершена.')
    holder = active(item)
    timestamp = now().isoformat()
    query = {'_id': item_id, 'revision': revision, 'kind': 'news', 'telegram_draft': True,
             'status': item['status']}
    if holder and holder['actor'] == actor:
        query.update(guard(item, actor))
        value = {**holder, 'until': (now() + TTL).isoformat()}
    else:
        if holder:
            raise HTTPException(409, 'Карточку редактирует ' + holder['name'] + '.')
        query['$and'] = [{'$or': [{'review_claim': None}, {'review_claim.until': {'$lte': timestamp}}]},
                         {'$or': [{'status': {'$in': ['pending', 'conflict']}},
                                  {'status': 'publishing', 'lease_until': {'$lt': timestamp}}]}]
        user = await db.users.find_one({'_id': actor}, {'username': 1})
        name = str((user or {}).get('username') or actor)[:180]
        value = {'actor': actor, 'name': name, 'until': (now() + TTL).isoformat(), 'id': secrets.token_hex(12)}
    return _saved(await db.editorial_imports.find_one_and_update(query,
        {'$set': {'review_claim': value}}, return_document=_after()))


async def touch(db, item_id, revision, actor, *, claim_id=None):
    item = await _item(db, item_id, revision, actor)
    if item.get('status') not in STATUSES:
        raise HTTPException(409, 'Работа с этой карточкой уже завершена.')
    query = {'_id': item_id, 'revision': revision, 'status': {'$in': list(STATUSES)},
             **guard(item, actor, claim_id=claim_id)}
    return _saved(await db.editorial_imports.find_one_and_update(query,
        {'$set': renewal(item)}, return_document=_after()))


async def release(db, item_id, revision, actor, *, claim_id=None):
    item = await _item(db, item_id, revision, actor)
    if item.get('status') not in STATUSES:
        raise HTTPException(409, 'Работа с этой карточкой уже завершена.')
    query = {'_id': item_id, 'revision': revision, 'status': {'$in': list(STATUSES)},
             **guard(item, actor, claim_id=claim_id),
             '$or': [{'status': {'$ne': 'publishing'}}, {'lease_until': {'$lt': now().isoformat()}}]}
    return _saved(await db.editorial_imports.find_one_and_update(query,
        {'$unset': {'review_claim': ''}}, return_document=_after()))
