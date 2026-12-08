"""Search projection of public words, never an unrestricted walk of stored JSON."""
import re
import asyncio
import weakref
from collections import OrderedDict
from urllib.parse import urlsplit, quote

from services.html_text import plain_text, normalize_person_rich_text
from services.page_metadata import canonical_document_url
from services.crud import convert_objectids_to_strings
from utils.search import literal_search_pattern, normalize_search_text
from services.service_pages import is_support_article, is_removed_path


PUBLIC_SEARCH_STATUS = {'status': {'$in': [None, '', 'published', 'draft']}}
JURY_PATH = 'kvn/vl-kvn/vl-jury'
JURY_TITLE = 'Статистика жюри Высшей лиги КВН'
JURY_ALIASES = ('Жюри Высшей лиги', 'Жюри вышки')

# Only text consumed by a public renderer belongs here. Identifiers, URL targets,
# media filenames, SEO and quiz answers must never become searchable content.
MODULE_TEXT_FIELDS = {
    'text_block': ('title', 'content'), 'html': ('content',),
    'text': ('content_html', 'content'), 'quote': ('text', 'author'),
    'image': ('caption',), 'gallery': ('title',), 'video': ('title', 'caption'),
    'timeline': ('title', 'period', 'events.date', 'events.year', 'events.title',
                 'events.description', 'content_html', 'content'),
    'table': ('title', 'description', 'headers', 'rows', 'content'),
    'hero_card': ('caption', 'facts.label', 'facts.title', 'facts.value'),
    'person_card': ('name', 'role', 'description'),
    'related_links': ('title', 'links.title'), 'tags': ('tags',),
    'team_members': ('title', 'members.name', 'members.role', 'items.name', 'items.role'),
    'tv_appearances': ('title', 'items.title', 'items.name', 'items.description'),
    'games_list': ('title', 'items.title', 'items.name', 'items.description'),
    'episodes_list': ('title', 'items.title', 'items.name', 'items.description'),
    'participants': ('title', 'items.name', 'items.facts.title', 'items.facts.value'),
    'card_collection': ('tabs.title', 'tabs.groups.title', 'tabs.groups.cards.name',
                        'tabs.groups.cards.title'),
}
SEASON_FIELDS = ('year', 'season_number', 'intro_html', 'hosts', 'host', 'editors',
                 'additional_notes', 'all_teams.name', 'all_teams.team_name', 'all_teams.city',
                 'stages.name', 'stages.title', 'stages.notes', 'stages.comment',
                 'stages.additional_teams.name', 'stages.additional_teams.team_name',
                 'stages.additional_notes', 'stages.games.name', 'stages.games.title',
                 'stages.games.date', 'stages.games.host', 'stages.games.jury',
                 'stages.games.notes', 'stages.games.teams.team_name', 'stages.games.teams.city',
                 'stages.games.teams.notes', 'extra_sections')
NOTE_FIELDS = ('title', 'content', 'text', 'description', 'html', 'name', 'value')
RESULT_FIELDS = (
    '_id', 'id', 'slug', 'full_path', 'title', 'name', 'full_name', 'status',
    'photo', 'logo', 'poster', 'cover_image', 'important', 'excerpt', 'description', 'tags',
    'primary_tag', 'show_id', 'parent_id', 'facts', 'bio', 'show', 'url',
)
SEARCH_PROJECTION = {field: 1 for field in (*RESULT_FIELDS, 'aliases', 'modules', 'content',
                                           'intro_text', 'season_data', 'page_format', 'history', 'updated_at')}


def _values(value, path):
    if isinstance(value, (list, tuple)):
        for item in value:
            yield from _values(item, path)
    elif path and isinstance(value, dict):
        yield from _values(value.get(path[0]), path[1:])
    elif not path:
        yield value


def _text_values(value):
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        yield plain_text(normalize_person_rich_text(str(value)))
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _text_values(item)
    elif isinstance(value, dict):
        for key in NOTE_FIELDS:
            if key in value:
                yield from _text_values(value[key])


def _field_text(document, fields):
    for field in fields:
        for value in _values(document, field.split('.')):
            yield from _text_values(value)


def public_search_document(document, kind):
    """Apply a public heading that is provided by a specialized page renderer."""
    if kind == 'kvn' and str(document.get('full_path') or '').strip('/') == JURY_PATH:
        aliases = document.get('aliases') or []
        aliases = aliases if isinstance(aliases, list) else [aliases]
        return {**document, 'title': JURY_TITLE, 'aliases': list(dict.fromkeys([*aliases, *JURY_ALIASES]))}
    return document


def facts_are_visible(document, kind):
    if kind in {'article', 'quiz'}: return False
    if kind not in {'person', 'team', 'show'}: return True
    return any(module.get('type') == 'facts_table' and module.get('visible') is not False
               for module in document.get('modules') or [] if isinstance(module, dict))


def visible_search_text(document, kind, *, include_names=True):
    document = public_search_document(document, kind)
    parts = list(_field_text(document, ('title', 'name', 'full_name', 'excerpt') if include_names else ('excerpt',)))
    canonical_season = kind == 'kvn' and document.get('page_format') != 'modules' and isinstance(document.get('season_data'), dict)
    modules = document.get('modules') or []
    if not canonical_season:
        selected = sorted((module for module in modules if isinstance(module, dict) and module.get('visible') is not False),
                          key=lambda module: module.get('order') or 0)
        if kind == 'article' and selected and selected[0].get('type') == 'image': selected = selected[1:]
        for module in selected:
            if not isinstance(module, dict) or module.get('visible') is False:
                continue
            module_type = module.get('type')
            data = module.get('data') or {}
            if kind == 'quiz' and module_type not in {'text_block', 'image', 'quote', 'tags'}: continue
            if module_type == 'participants' and kind != 'show': continue
            if module_type == 'text' and kind != 'person':
                continue
            if kind == 'team' and module_type == 'text_block' and str(data.get('title') or '').lower().startswith('список игр команды'):
                continue
            fields = MODULE_TEXT_FIELDS.get(module_type, ())
            if kind == 'person' and module_type in {'text', 'text_block', 'timeline'}:
                data = {**data, 'content': data.get('content_html') or data.get('content')}
                fields = tuple(field for field in fields if field != 'content_html')
            elif module_type == 'timeline':
                fields = tuple(field for field in fields if field not in {'period', 'content_html', 'content'})
            # Only rendered table cells, not styling/column configuration.
            if module_type == 'table':
                fields = tuple(field for field in fields if field != 'rows')
                if data.get('rows'): fields = tuple(field for field in fields if field != 'content')
                for row in data.get('rows') or []:
                    if isinstance(row, (list, tuple)):
                        parts.extend(_text_values(row))
            parts.extend(_field_text(data, fields))
    if canonical_season:
        parts.extend(_field_text(document['season_data'], SEASON_FIELDS))
    elif kind not in {'person', 'article'}:
        parts.extend(_field_text(document, ('description', 'intro_text')))
    if kind in {'article', 'news'} and not modules:
        parts.extend(_field_text(document, ('content',)))
    if kind == 'team':
        parts.extend(_field_text(document, ('history',)))
    if facts_are_visible(document, kind):
        facts = document.get('facts')
        if isinstance(facts, dict):
            for key, value in facts.items():
                parts.extend(_text_values(key))
                parts.extend(_text_values(value))
    return ' '.join(part for part in parts if part)


def visible_text_matches(text, query):
    """Words may cross markup boundaries; punctuation remains literal."""
    haystack = normalize_search_text(text)
    return all(re.search(literal_search_pattern(word), haystack, re.I)
               for word in normalize_search_text(query).split())


def search_result(document, kind, *, text='', query=''):
    if kind == 'article' and is_support_article(document):
        return None
    if kind in {'section', 'wiki', 'kvn'} and is_removed_path(document.get('full_path')):
        return None
    document = public_search_document(document, kind)
    result = {key: document[key] for key in RESULT_FIELDS if key in document}
    for key in ('title', 'name', 'full_name'):
        if isinstance(result.get(key), str): result[key] = plain_text(result[key])
    if kind in {'section', 'wiki'}:
        full_path = document.get('full_path')
        if not isinstance(full_path, str) or not full_path.strip('/'):
            return None
        path = quote('/' + full_path.strip('/'), safe='/')
    else:
        collection = {'person': 'people', 'team': 'teams', 'city': 'cities', 'quiz': 'quizzes',
                      'article': 'articles', 'news': 'news', 'show': 'shows', 'kvn': 'kvn'}[kind]
        try:
            path = urlsplit(canonical_document_url(collection, document, site_origin='https://humorpedia.ru')).path
        except (ValueError, TypeError):
            return None
    result['path'] = path
    for key in ('description', 'excerpt'):
        if key in result:
            result[key] = plain_text(result[key])[:220]
    if 'facts' in result:
        facts = result['facts']
        result['facts'] = {'Город': plain_text(facts['Город'])[:100]} if facts_are_visible(document, kind) and isinstance(facts, dict) and isinstance(facts.get('Город'), str) else {}
    if 'bio' in result:
        bio = result['bio']
        result['bio'] = {'occupation': bio.get('occupation') or []} if isinstance(bio, dict) else {}
    if text: result['search_excerpt'] = search_excerpt(text, query)
    return convert_objectids_to_strings(result)


def search_excerpt(text, query):
    normalized = normalize_search_text(text)
    first = normalize_search_text(query).split()[0] if query else ''
    position = normalized.find(first) if first else 0
    start = max(0, position - 70)
    return ('…' if start else '') + text[start:start + 220] + ('…' if len(text) > start + 220 else '')


# A separate projection for each database and family. Weak ownership and a hard
# bound prevent temporary databases from accumulating in a long-lived process.
_PROJECTIONS = OrderedDict()
_MANIFEST_FIELDS = {'_id': 1, 'updated_at': 1, 'status': 1, 'slug': 1, 'full_path': 1}


def _version(document):
    return tuple(document.get(key) for key in ('updated_at', 'status', 'slug', 'full_path'))


async def load_search_projection(database, collection_name, kind):
    """Refresh compact strings from a cheap manifest, then fetch changed IDs in batches.

    Public writes update updated_at. Legacy rows without a version are re-read on
    every request, so they cannot get stuck in the process-local projection.
    """
    key = (id(database), collection_name)
    entry = _PROJECTIONS.get(key)
    if entry is None or entry['owner']() is not database:
        try:
            owner = weakref.ref(database, lambda ref, cache_key=key: _PROJECTIONS.pop(cache_key, None))
        except TypeError:
            owner = lambda: None
        entry = {'owner': owner, 'lock': asyncio.Lock(), 'versions': {}, 'rows': {}}
        _PROJECTIONS[key] = entry
        while len(_PROJECTIONS) > 40:
            _PROJECTIONS.popitem(last=False)
    _PROJECTIONS.move_to_end(key)
    collection = getattr(database, collection_name)
    async with entry['lock']:
        manifest = await collection.find(PUBLIC_SEARCH_STATUS, _MANIFEST_FIELDS).to_list(None)
        current = {str(item['_id']): item for item in manifest}
        changed = [item['_id'] for item_id, item in current.items()
                   if not item.get('updated_at') or entry['versions'].get(item_id) != _version(item)]
        rows = {item_id: row for item_id, row in entry['rows'].items() if item_id in current}
        for item_id in changed: rows.pop(str(item_id), None)
        for start in range(0, len(changed), 400):
            query = {'_id': {'$in': changed[start:start + 400]}, **PUBLIC_SEARCH_STATUS}
            cursor = collection.find(query, SEARCH_PROJECTION).batch_size(100)
            async for document in cursor:
                item_id = str(document['_id'])
                document = public_search_document(document, kind)
                result = search_result(document, kind)
                if result is None:
                    rows.pop(item_id, None)
                    continue
                body = visible_search_text(document, kind, include_names=False)
                # Only names/aliases and the compact DTO survive the refresh.
                names = {**result, 'aliases': list(_text_values(document.get('aliases') or []))}
                heading = ' '.join(_field_text(document, ('title', 'name', 'full_name')))
                rows[item_id] = (names, body, normalize_search_text(body), normalize_search_text(heading))
        entry['rows'] = rows
        entry['versions'] = {item_id: _version(item) for item_id, item in current.items()}
        return tuple(rows.values())
