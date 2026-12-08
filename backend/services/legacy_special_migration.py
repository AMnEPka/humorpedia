"""Pure preparation helpers for a narrowly scoped, reversible legacy migration."""
from copy import deepcopy
import hashlib
import json
import re
import uuid
from pathlib import Path

from services.modx_content import image_url

CHUNK_IDS = set(range(57, 64)) | set(range(70, 77)) | set(range(81, 89))


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def load_legacy_package(source_root):
    root = Path(source_root).resolve()
    raw = (root / 'manifest.json').read_bytes()
    manifest = json.loads(raw)
    chunks, hashes = {}, {}
    for row in manifest['elements']:
        if row['key'].split(':')[0] != 'htmlsnippets' or int(row['metadata']['id']) not in CHUNK_IDS:
            continue
        payload = row['payload']
        if not re.fullmatch(r'elements/htmlsnippets/[1-9][0-9]*\.tpl', payload):
            raise ValueError('Unexpected legacy payload path')
        path = root / payload
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError('Legacy payload leaves snapshot')
        content = path.read_bytes()
        actual = hashlib.sha256(content).hexdigest()
        if actual != row['code_sha256']:
            raise ValueError('Legacy payload hash mismatch')
        name = row['metadata']['name']
        chunks[name] = content.decode('utf-8')
        hashes[name] = actual
    if len(chunks) != len(CHUNK_IDS):
        raise ValueError('Legacy special chunks are incomplete')
    return {'format': 1, 'chunks': chunks, 'chunk_hashes': hashes,
            'source_hash': digest(hashes), 'manifest_sha256': hashlib.sha256(raw).hexdigest()}


def remap_collection(collection, mapper):
    from models.show_episode import safe_link
    result = deepcopy(collection)
    for tab in result.get('tabs', []):
        for group in tab.get('groups', []):
            for card in group.get('cards', []):
                original = card.get('url')
                mapped = mapper.map(original) if original and original != '#' else None
                try:
                    card['url'] = safe_link(mapped)
                except ValueError:
                    card['url'] = None
                card['image'] = image_url(card.get('image'))
    return result


def with_archive_module(document, key, collection=None):
    result = deepcopy(document)
    modules = result.setdefault('modules', [])
    module_type = 'card_collection' if key == 'ultimate' else 'episode_archive'
    data = deepcopy(collection) if key == 'ultimate' else {'archive_key': key}
    source_hash = digest(data)
    identifier = str(uuid.uuid5(uuid.NAMESPACE_URL, 'humorpedia:legacy-special-module:' + key))
    existing = next((m for m in modules if m.get('id') == identifier), None)
    if existing:
        stored_hash = existing.get('data', {}).get('_legacy_source_hash') or existing.get('legacy_source_hash')
        if existing.get('type') != module_type or stored_hash != source_hash:
            raise ValueError('Existing imported module differs from this legacy source')
        # Keep subsequent editor changes on an identical source retry.
        return result
    if any(m.get('type') == module_type for m in modules):
        raise ValueError('Target already has an independently authored archive module')
    if key == 'ultimate':
        for module in modules:
            if module.get('type') == 'text_block' and isinstance(module.get('data', {}).get('content'), str):
                module['data']['content'] = module['data']['content'].replace('[[$ultimate1]]', '')
    orders = [m.get('order', index) for index, m in enumerate(modules)]
    # PageModule preserves arbitrary data keys but drops unknown outer fields.
    data['_legacy_source_hash'] = source_hash
    modules.append({'id': identifier, 'type': module_type, 'order': max(orders, default=-1) + 1,
                    'visible': True, 'title': 'Сборные КВН' if key == 'ultimate' else 'Вопросы по выпускам',
                    'data': data})
    return result
