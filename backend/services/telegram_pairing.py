"""Single-use enrollment for the second, explicitly designated site administrator."""
import hashlib
import re
import secrets

from services.telegram_jobs import SETTINGS, later
from services.editorial_imports import now_iso
from utils.auth import ROLE_ADMIN, is_active_staff


async def eligible(db, state):
    peer = (state or {}).get('peer') or {}
    actor = peer.get('actor')
    if not actor or actor == state['actor'] or peer.get('chat') == state['owner']:
        return False
    user = await db.users.find_one({'_id': actor}, {'role': 1, 'active': 1, 'banned': 1})
    return is_active_staff(user) and user['role'] == ROLE_ADMIN


def fingerprint(code):
    return hashlib.sha256(code.encode('ascii')).hexdigest()


async def issue(db, actor):
    state = await db.telegram_news_state.find_one({'_id': SETTINGS, 'peer.actor': actor})
    if not await eligible(db, state):
        return None
    username = state.get('bot_username') or ''
    if not re.fullmatch(r'[A-Za-z0-9_]{5,32}', username):
        return None
    code = secrets.token_urlsafe(32)
    until = later(300)
    updated = await db.telegram_news_state.update_one(
        {'_id': SETTINGS, 'bot': state['bot'], 'bot_username': username,
         'peer.actor': actor, 'peer.chat': {'$exists': False}},
        {'$set': {'peer.invite': fingerprint(code), 'peer.until': until}})
    if not updated.modified_count:
        return None
    return {'link': f'https://t.me/{username}?start=join_{code}', 'until': until}


async def redeem(db, bot, chat, code):
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}', code) or type(chat) is not int or chat <= 0:
        return False
    condition = {'_id': SETTINGS, 'bot': bot, 'owner': {'$ne': chat},
                 'peer.chat': {'$exists': False}, 'peer.invite': fingerprint(code)}
    state = await db.telegram_news_state.find_one(condition)
    if not await eligible(db, state):
        return False
    updated = await db.telegram_news_state.update_one(
        {**condition, 'peer.actor': state['peer']['actor'], 'peer.until': {'$gt': now_iso()}},
        {'$set': {'peer.chat': chat, 'peer.paired_at': now_iso()},
         '$unset': {'peer.invite': '', 'peer.until': ''}})
    return updated.modified_count == 1
