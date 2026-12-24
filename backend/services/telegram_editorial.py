"""Private Telegram news drafts. No transport, AI, scheduling or implicit approval.

save_draft accepts only a pristine pending news import (revision 1, no target).
It atomically retains telegram_original, sets telegram_draft=True and advances
the revision. revise changes only title/body. publish is the separate, explicit
second confirmation and delegates to editorial_imports.approve_item. The actor
and revision are supplied by the authenticated transport, never by source text.
body_text/source_text return plain text, not HTML or a public source excerpt.
"""
from copy import deepcopy
from datetime import datetime, timezone
from functools import wraps
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
import json
import re
import unicodedata
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from services.source_registry import canonical_url, source_for_url
from services import review_claims


SOURCES = frozenset({'zhaba', '24smi', 'vokrugtv'})
TITLE_LIMIT = 180
BODY_LIMIT = 1450
SITE_NAME = re.compile(r'(?:х?умор|юмор)педи[а-яё]*', re.I)
URL = re.compile(r'(?:[a-z][a-z0-9+.-]*://|www\.|(?<!\w)[a-z0-9-]+\.(?:[a-z]{2,}|рф)(?:\b|/))', re.I)
SLUG = re.compile(r'[a-z0-9]+(?:[-_][a-z0-9]+)*\Z')


def _imports():
    from services import editorial_imports
    return editorial_imports


def _require(ok, detail, status=422):
    if not ok:
        raise HTTPException(status, detail)


def _errors(function):
    @wraps(function)
    async def guarded(*args, **kwargs):
        try:
            return await function(*args, **kwargs)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(503, 'Не удалось завершить действие. Обновите карточку и повторите.') from exc
    return guarded


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


class _Plain(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.blocked = 0

    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'style', 'iframe', 'object'}:
            self.blocked += 1
        elif not self.blocked:
            if tag == 'br':
                self.parts.append('\n')
            elif tag in {'p', 'div', 'li', 'h1', 'h2', 'h3', 'blockquote'}:
                self.parts.append('\n\n')

    def handle_endtag(self, tag):
        if tag in {'script', 'style', 'iframe', 'object'}:
            self.blocked = max(0, self.blocked - 1)
        elif not self.blocked and tag in {'p', 'div', 'li', 'h1', 'h2', 'h3', 'blockquote'}:
            self.parts.append('\n\n')

    def handle_data(self, value):
        if not self.blocked:
            self.parts.append(value)


def _plain(content):
    parser = _Plain()
    parser.feed(content if isinstance(content, str) else '')
    parser.close()
    text = '\n'.join(' '.join(line.split()) for line in ''.join(parser.parts).splitlines())
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def body_text(item):
    return _plain((item.get('payload') or {}).get('content'))


def source_text(item):
    original = item.get('telegram_original')
    if isinstance(original, dict):
        return _plain(original.get('content'))
    return '' if item.get('telegram_draft') is True else body_text(item)


def _html(text):
    return '<p>' + escape(text, quote=False).replace('\n\n', '</p><p>').replace('\n', '<br>') + '</p>'


def _text(value, field):
    _require(isinstance(value, str), 'Нужен обычный текст.')
    _require(not any(unicodedata.category(c).startswith('C') and c not in '\n\r\t' for c in value), 'Удалите скрытые и управляющие символы.')
    value = value.replace('\r\n', '\n').replace('\r', '\n')
    value = ' '.join(value.split()) if field == 'title' else re.sub(r'\n{3,}', '\n\n', '\n'.join(' '.join(line.split()) for line in value.splitlines())).strip()
    _require(bool(value) and len(value) <= (TITLE_LIMIT if field == 'title' else BODY_LIMIT),
             'Заголовок должен содержать от 1 до 180 знаков.' if field == 'title' else 'Текст должен содержать от 1 до 1450 знаков.')
    _require('<' not in value and '>' not in value and not URL.search(value), 'Используйте обычный текст без HTML и произвольных ссылок.')
    _require(not SITE_NAME.search(value), 'Название сайта нужно писать латиницей: humorpedia.')
    return value


def _validate_text(item, title, body):
    title, body = _text(title, 'title'), _text(body, 'body')
    original = ' '.join(source_text(item).casefold().split())
    _require(bool(original), 'Исходный текст отсутствует. Нужна проверка редактора.')
    _require(original not in ' '.join(body.casefold().split()), 'Нужен самостоятельный краткий текст, а не полная копия источника.')
    return title, body


def _identity(item):
    from services.telegram_digest import require_editable
    require_editable(item)
    _require(item.get('kind') == 'news' and item.get('source_id') in SOURCES, 'Этот материал не поддерживается ботом.')
    try:
        url = canonical_url(item['source']['url'])
        source = source_for_url(url)
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(422, 'Некорректный источник материала.') from exc
    path = urlsplit(url).path
    news_path = path.startswith('/news/') if source.id == '24smi' else path.startswith('/article/show/') if source.id == 'vokrugtv' else path.startswith('/zhabqua/')
    _require(source.id == item['source_id'] and news_path, 'Источник не соответствует новостному материалу.')
    _require(item.get('target_id') is None, 'Бот не обновляет существующие новости.', 409)
    _require(isinstance(item.get('payload'), dict), 'Отсутствует текст материала.')
    return url, source


def _version(item, revision, actor):
    _require(type(revision) is int and revision >= 1, 'Некорректная ревизия.')
    _require(isinstance(actor, str) and bool(actor.strip()) and not any(ord(c) < 32 for c in actor), 'Не указан редактор.')
    _require(item.get('revision') == revision, 'Карточка изменена. Обновите её.', 409)


def _repeat(item, revision, actor, action, request):
    last = item.get('telegram_last_action') or {}
    return (type(revision) is int and item.get('revision') == revision + 1 and item.get('status') == 'pending'
            and item.get('telegram_draft') is True and last == {
                'action': action, 'revision': revision, 'actor': actor,
                'request': _digest(request), 'payload': _digest(item.get('payload'))})


def _source_pattern(url):
    parts = urlsplit(url)
    if parts.hostname == 't.me':
        host, path = r'(?:t\.me|telegram\.me)', r'(?:/s)?' + re.escape(parts.path)
    else:
        host = r'(?:www\.)?' + re.escape(parts.hostname.removeprefix('www.'))
        path = re.escape(parts.path.rstrip('/'))
    return r'^https?://' + host + r'(?::443)?' + path + r'/?(?:[?#].*)?$'


async def _unused_source(db, item, *, publishing=False):
    url, _ = _identity(item)
    from services import telegram_digest
    parent = await telegram_digest.allow_source(db, item)
    pattern = {'$regex': _source_pattern(url), '$options': 'i'}
    rows = await db.news.find({'$or': [{'import_source_url': pattern}, {'sources.url': pattern},
                                    {'_id': str(uuid5(NAMESPACE_URL, url))}]}).to_list(None)
    for row in rows:
        own = (publishing and row.get('editorial_import_id') == item['_id']
               and row.get('editorial_import_revision') == item['revision'])
        own = own or await telegram_digest.sibling(db, item, row, parent)
        _require(own, 'Этот источник уже использован в новости. Автоматическое обновление запрещено.', 409)


async def _save(db, item, revision, actor, action, request, payload, *, first=False, claim_id=None):
    marker = {'action': action, 'revision': revision, 'actor': actor,
              'request': _digest(request), 'payload': _digest(payload)}
    updates = {'payload': payload, 'telegram_last_action': marker, 'updated_at': datetime.now(timezone.utc).isoformat()}
    condition = {'_id': item['_id'], 'status': 'pending', 'revision': revision, 'kind': 'news',
                 'source_id': item['source_id'], 'source': item['source'], 'target_id': None, 'payload': item['payload']}
    if first:
        condition.update(telegram_draft={'$ne': True}, telegram_original={'$exists': False})
        updates.update(telegram_draft=True, telegram_original={key: deepcopy(item['payload'].get(key, '')) for key in ('title', 'content', 'excerpt')})
    else:
        condition['telegram_draft'] = True
    condition.update(review_claims.guard(item, actor, claim_id=claim_id))
    updates.update(review_claims.renewal(item))
    from pymongo import ReturnDocument
    saved = await db.editorial_imports.find_one_and_update(condition,
        {'$set': updates, '$inc': {'revision': 1}, '$push': {'audit': {
            'action': 'telegram_' + action, 'actor': actor, 'at': updates['updated_at']}}}, return_document=ReturnDocument.AFTER)
    _require(saved is not None, 'Карточка изменена другим редактором. Обновите её.', 409)
    return saved


@_errors
async def save_draft(db, item_id, revision, title, body, actor):
    item = await _imports().get_item(db, item_id)
    _identity(item)
    title, body = _validate_text(item, title, body)
    request = {'title': title, 'body': body}
    if _repeat(item, revision, actor, 'saved', request):
        return item
    _version(item, revision, actor)
    _require(revision == 1 and item.get('status') == 'pending' and item.get('telegram_draft') is not True
             and 'telegram_original' not in item, 'Первый черновик доступен только для нового материала без правок редактора.', 409)
    await _unused_source(db, item)
    await _imports().ensure_not_partially_published(db, item)
    payload = deepcopy(item['payload'])
    payload.update(title=title, content=_html(body), excerpt='')
    return await _save(db, item, revision, actor, 'saved', request, payload, first=True)


@_errors
async def revise(db, item_id, revision, field, value, actor, *, claim_id=None):
    _require(field in {'title', 'body'}, 'Можно изменить только заголовок или текст.')
    item = await _imports().get_item(db, item_id)
    _identity(item)
    value = _text(value, field)
    request = {'field': field, 'value': value}
    if _repeat(item, revision, actor, 'revised', request):
        return await review_claims.touch(db, item_id, item['revision'], actor, claim_id=claim_id)
    _version(item, revision, actor)
    _require(item.get('status') == 'pending' and item.get('telegram_draft') is True, 'Этот черновик уже недоступен для правки.', 409)
    await _imports().ensure_not_partially_published(db, item)
    title, body = _validate_text(item, value if field == 'title' else item['payload'].get('title'),
                                value if field == 'body' else body_text(item))
    payload = deepcopy(item['payload'])
    if field == 'title':
        payload['title'] = title
    else:
        payload['content'] = _html(body)
    return await _save(db, item, revision, actor, 'revised', request, payload, claim_id=claim_id)


async def _lookup(db, collection, identity):
    _require(isinstance(identity, str) and bool(identity), 'Некорректная привязка материала.')
    ids = [identity]
    if re.fullmatch(r'[a-fA-F0-9]{24}', identity):
        from bson import ObjectId
        ids.append(ObjectId(identity))
    hits = await db[collection].find({'$or': [{'_id': {'$in': ids}}, {'id': identity}]}).limit(2).to_list(2)
    _require(len(hits) == 1 and hits[0].get('status') == 'published' and not hits[0].get('hidden') and not hits[0].get('excluded'),
             'Связанная страница скрыта, отсутствует или неоднозначна.')
    return hits[0]


async def _links(db, payload):
    names = {}
    for collection, field in [('people', 'related_person_ids'), ('shows', 'related_show_ids')]:
        _require(isinstance(payload.get(field, []), list), 'Некорректные привязки материала.')
        for identity in dict.fromkeys(payload.get(field, [])):
            doc = await _lookup(db, collection, identity)
            path = doc.get('slug') if collection == 'people' else doc.get('full_path') or doc.get('slug')
            _require(isinstance(path, str) and all(SLUG.fullmatch(part) for part in path.split('/'))
                     and (collection != 'people' or '/' not in path), 'Некорректный адрес связанной страницы.')
            current, seen = doc, set()
            while collection == 'shows' and current.get('parent_id'):
                parent = str(current['parent_id'])
                _require(parent not in seen, 'Некорректная иерархия шоу.')
                seen.add(parent)
                current = await _lookup(db, 'shows', parent)
            href = '/' + collection + '/' + path
            for name in (doc.get('full_name'), doc.get('title')):
                if not isinstance(name, str) or not name.strip() or collection == 'people' and len(name.split()) < 2:
                    continue
                names.setdefault(name, set()).add(href)
    return {name: next(iter(hrefs)) for name, hrefs in names.items() if len(hrefs) == 1}


def _linked_html(body, names):
    if not names:
        return _html(body)
    pattern = re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r')(?!\w)')
    out, offset, linked = [], 0, set()
    for match in pattern.finditer(body):
        name, href = match.group(), names[match.group()]
        # A one-word show name must be explicitly quoted, not an ordinary noun.
        quoted = match.start() > 0 and match.end() < len(body) and body[match.start()-1] in '«"“' and body[match.end()] in '»"”'
        out.append(escape(body[offset:match.start()], quote=False))
        text = escape(name, quote=False)
        out.append(f'<a href="{escape(href, quote=True)}">{text}</a>' if href not in linked and (len(name.split()) > 1 or quoted) else text)
        if len(name.split()) > 1 or quoted:
            linked.add(href)
        offset = match.end()
    out.append(escape(body[offset:], quote=False))
    return '<p>' + ''.join(out).replace('\n\n', '</p><p>').replace('\n', '<br>') + '</p>'


async def publication_values(db, item):
    """Called again inside the normal approval lease, including admin approval."""
    _, source = _identity(item)
    _require(item.get('telegram_draft') is True and item.get('status') in {'pending', 'publishing'}, 'Нет готового черновика Telegram.', 409)
    title, body = _validate_text(item, item['payload'].get('title'), body_text(item))
    _require(item['payload'].get('title') == title and item['payload'].get('excerpt', '') == '' and item['payload'].get('content') == _html(body),
             'Верните обычный текст без анонса, оформления и произвольных ссылок.')
    await _unused_source(db, item, publishing=True)
    names = await _links(db, item['payload'])
    return {'content': _linked_html(body, names), 'excerpt': '',
            'sources': [{'title': source.name, 'url': canonical_url(item['source']['url'])}]}


@_errors
async def publish(db, item_id, revision, actor, *, claim_id=None):
    item = await _imports().get_item(db, item_id)
    _identity(item)
    _version(item, revision, actor)
    _require(item.get('telegram_draft') is True, 'Сначала подготовьте черновик.', 409)
    _require(item.get('status') in {'pending', 'publishing', 'accepted'}, 'Материал отклонён или изменён. Обновите карточку.', 409)
    if item.get('status') != 'accepted':
        review_claims.guard(item, actor, claim_id=claim_id)
    return await _imports().approve_item(db, item_id, revision, actor, **({'claim_id': claim_id} if claim_id is not None else {}))


@_errors
async def reject(db, item_id, revision, actor, *, claim_id=None):
    item = await _imports().get_item(db, item_id)
    _identity(item)
    _version(item, revision, actor)
    _require(item.get('status') in {'pending', 'conflict', 'rejected'}, 'Публикуемый или утверждённый материал отклонить нельзя.', 409)
    if item.get('status') != 'rejected':
        review_claims.guard(item, actor, claim_id=claim_id)
    return await _imports().reject_item(db, item_id, revision, actor, **({'claim_id': claim_id} if claim_id is not None else {}))
