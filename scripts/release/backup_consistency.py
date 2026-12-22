"""Small BSON inventories shared by host recovery points and independent PC copies.

Programs are deliberately self contained: the backend receives their source over stdin.
Only the nine documented top-level view counters are ignored for consistency.
Raw archive/restore inventories always retain every byte, including those counters.
"""

COMPARE_PROGRAM = r'''
import hashlib, json

IGNORED_VIEW_COLLECTIONS = frozenset('humorpedia.' + name for name in
    ('people', 'teams', 'news', 'articles', 'kvn', 'shows', 'quizzes', 'cities', 'sections'))

def compare_snapshots(before, after):
    changes = []
    for collection in sorted(set(before) | set(after)):
        left, right = before.get(collection), after.get(collection)
        if left is None or right is None:
            changes.append({'collection': collection, 'fields': ['$collection']})
            continue
        fields = []
        if left['count'] != right['count']:
            fields.append('$documents')
        if left['schema_sha256'] != right['schema_sha256']:
            fields.append('$schema')
        old_fields, new_fields = left['field_sha256'], right['field_sha256']
        fields.extend(name for name in sorted(set(old_fields) | set(new_fields))
                      if old_fields.get(name) != new_fields.get(name))
        if left['consistency_sha256'] != right['consistency_sha256'] and not fields:
            fields.append('$document')
        if fields:
            changes.append({'collection': collection, 'fields': fields})
    return changes

def safe_change_summary(changes):
    # JSON escaping prevents control characters/newlines in user-defined field names.
    # Bound messages even if a document has an unusually large number of fields.
    def label(value):
        return json.dumps(value[:160] + ('...' if len(value) > 160 else ''), ensure_ascii=True)
    parts = []
    for change in changes[:20]:
        fields = change['fields']
        part = label(change['collection']) + ': ' + ', '.join(label(x) for x in fields[:20])
        if len(fields) > 20:
            part += ', ...'
        parts.append(part)
    if len(changes) > 20:
        parts.append('...')
    return '; '.join(parts)

def fingerprint(snapshot):
    # Full raw hashes are intentionally omitted only from this stability identity.
    stable = {name: {key: value for key, value in item.items() if key != 'sha256'}
              for name, item in snapshot.items()}
    return hashlib.sha256(json.dumps(stable, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
'''

BSON_PROGRAM = r'''
import struct
from bson import BSON
from bson.raw_bson import RawBSONDocument
from bson.codec_options import CodecOptions

RAW_CODEC = CodecOptions(document_class=RawBSONDocument)

def bson_elements(data):
    """Yield exact top-level BSON elements, including their type/name bytes.

    Do not decode/re-encode values: deprecated BSON types and numeric types must
    remain distinguishable. Embedded documents, arrays and binary stay opaque.
    """
    size = len(data)
    if size < 5 or struct.unpack_from('<i', data)[0] != size or data[-1] != 0:
        raise ValueError('Invalid BSON document')
    pos = 4
    fixed = {1: 8, 6: 0, 7: 12, 8: 1, 9: 8, 10: 0, 16: 4,
             17: 8, 18: 8, 19: 16, 127: 0, 255: 0}
    def cstring(start):
        end = data.find(b'\x00', start, size - 1)
        if end < 0:
            raise ValueError('Invalid BSON cstring')
        return end + 1
    def length(start, minimum):
        if start + 4 > size - 1:
            raise ValueError('Invalid BSON length')
        result = struct.unpack_from('<i', data, start)[0]
        if result < minimum:
            raise ValueError('Invalid BSON length')
        return result
    while pos < size - 1:
        start = pos
        kind = data[pos]
        pos = cstring(pos + 1)
        name = data[start + 1:pos - 1].decode('utf8')
        if kind in fixed:
            pos += fixed[kind]
        elif kind in (2, 13, 14):
            pos += 4 + length(pos, 1)
        elif kind in (3, 4):
            pos += length(pos, 5)
        elif kind == 5:
            pos += 5 + length(pos, 0)
        elif kind == 11:
            pos = cstring(cstring(pos))
        elif kind == 12:
            pos += 4 + length(pos, 1) + 12
        elif kind == 15:
            pos += length(pos, 14)
        else:
            raise ValueError('Unsupported BSON type')
        if pos > size - 1:
            raise ValueError('Invalid BSON element')
        yield name, data[start:pos]
    if pos != size - 1:
        raise ValueError('Invalid BSON boundary')

class CollectionFingerprint:
    def __init__(self, namespace):
        self.ignore_views = namespace in IGNORED_VIEW_COLLECTIONS
        self.raw_hash = hashlib.sha256()
        self.stable_hash = hashlib.sha256()
        self.fields = {}
        self.count = 0

    def add(self, raw):
        raw = bytes(raw)  # PyMongo may expose RawBSONDocument.raw as memoryview.
        self.raw_hash.update(raw)
        def ignored_counter(name, value):
            if not self.ignore_views or name != 'views':
                return False
            # The exemption covers counters only, never arbitrary data named views.
            if value[0] == 16:
                return struct.unpack('<i', value[-4:])[0] >= 0
            if value[0] == 18:
                return struct.unpack('<q', value[-8:])[0] >= 0
            return False
        elements = [(name, value) for name, value in bson_elements(raw)
                    if not ignored_counter(name, value)]
        body = b''.join(value for _, value in elements)
        projected = struct.pack('<i', len(body) + 5) + body + b'\x00'
        self.stable_hash.update(projected)
        identity = next((value for name, value in elements if name == '_id'),
                        hashlib.sha256(projected).digest())
        for name, value in elements:
            field = self.fields.setdefault(name, hashlib.sha256())
            field.update(struct.pack('<I', len(identity)))
            field.update(identity)
            field.update(struct.pack('<I', len(value)))
            field.update(value)
        self.count += 1

    def finish(self, info, indexes):
        shape = BSON.encode({'options': info.get('options', {}),
                             'indexes': sorted(indexes, key=lambda item: item['name']),
                             'type': info.get('type')})
        return {'count': self.count, 'sha256': self.raw_hash.hexdigest(),
                'schema_sha256': hashlib.sha256(shape).hexdigest(),
                'consistency_sha256': self.stable_hash.hexdigest(),
                'field_sha256': {key: value.hexdigest() for key, value in sorted(self.fields.items())}}
'''

SNAPSHOT_PROGRAM = COMPARE_PROGRAM + BSON_PROGRAM + r'''
from pymongo import MongoClient
with MongoClient(**OPTIONS, serverSelectionTimeoutMS=10000, socketTimeoutMS=120000) as client:
    names = set(client.list_database_names()) - {'local', 'config'}
    if names != {'humorpedia', 'admin'}:
        raise RuntimeError('dedicated database inventory changed')
    inventory = {}
    for name in sorted(names):
        database = client[name]
        for info in database.list_collections():
            cname = info['name']
            collection = database[cname]
            accumulator = CollectionFingerprint(name + '.' + cname)
            for row in collection.with_options(codec_options=RAW_CODEC).find().sort('_id', 1):
                accumulator.add(row.raw)
            inventory[name + '.' + cname] = accumulator.finish(info, list(collection.list_indexes()))
    print(json.dumps(inventory, sort_keys=True))
'''

ASYNC_SNAPSHOT_PROGRAM = COMPARE_PROGRAM + BSON_PROGRAM + r'''
import asyncio
from utils.database import get_db
async def snapshot():
    database = await get_db()
    if database.name != DATABASE_NAME:
        raise ValueError('Unexpected backup database')
    infos = {info['name']: info async for info in await database.list_collections()
             if info['name'] in COLLECTION_NAMES}
    if not REQUIRED_COLLECTIONS <= set(infos):
        raise ValueError('Incomplete snapshot')
    inventory = {}
    for cname in sorted(infos):
        collection = database[cname]
        accumulator = CollectionFingerprint(database.name + '.' + cname)
        async for row in collection.with_options(codec_options=RAW_CODEC).find().sort('_id', 1):
            accumulator.add(row.raw)
        indexes = [item async for item in await collection.list_indexes()]
        inventory[database.name + '.' + cname] = accumulator.finish(infos[cname], indexes)
    print(json.dumps(inventory, sort_keys=True))
asyncio.run(asyncio.wait_for(snapshot(), timeout=150))
'''

# These exact definitions also run in the remote programs, without a host pymongo dependency.
exec(COMPARE_PROGRAM)
