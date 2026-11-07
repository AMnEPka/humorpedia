"""Reconcile approved projected changes into a full offline MongoDB JSONL copy.

No database/network access. Inputs stay immutable. Outputs and exact rollback
journal contain private data and must live outside Git (normally .cache/release).
Conflicts preserve current values and keep the result explicitly incomplete.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

MISSING = object()
MEDIA_FIELDS = {'photo', 'cover_image', 'logo', 'image', 'poster'}
DEMO_IDS = {f'demo-related-news-{n:02d}' for n in range(1, 11)}


def normalized(value):
    if isinstance(value, list):
        return [normalized(v) for v in value]
    if isinstance(value, dict):
        if len(value) == 1:
            for key in ('$numberInt', '$numberLong'):
                if key in value:
                    return int(value[key])
            if '$numberDouble' in value:
                return float(value['$numberDouble'])
        return {k: normalized(v) for k, v in value.items()}
    return value


def strict_hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def equal(a, b):
    return normalized(a) == normalized(b)


def key(row):
    doc = row['document']
    if '_id' not in doc:
        raise ValueError('Every row requires _id')
    return row['kind'], json.dumps(normalized(doc['_id']), sort_keys=True)


def indexed(rows):
    result = {}
    for row in rows:
        identity = key(row)
        if identity in result:
            raise ValueError('Duplicate identity: ' + str(identity))
        result[identity] = row
    return result


def recovered_urls(value):
    if isinstance(value, dict):
        return {k: recovered_urls(v) for k, v in value.items()}
    if isinstance(value, list):
        return [recovered_urls(v) for v in value]
    if isinstance(value, str):
        u = urlsplit(value)
        if u.scheme in ('http', 'https') and u.hostname in ('humorpedia.ru', 'www.humorpedia.ru') and u.path.startswith('/images/') and not u.query and not u.fragment:
            return '/media/imported' + u.path
    return value


def reconcile(base_rows, accepted_rows, current_rows, *, exclude_demo=False, resolutions=()):
    base, accepted, current = map(indexed, (base_rows, accepted_rows, current_rows))
    result = copy.deepcopy(current)
    conflicts = []
    resolved = set()
    for policy in resolutions:
        identity = policy['kind'], json.dumps(normalized(policy['id']), sort_keys=True)
        if identity in resolved:
            raise ValueError('Duplicate resolution policy')
        resolved.add(identity)
        existing = current.get(identity)
        current_hash = strict_hash(existing)
        if current_hash == policy['after_sha256']:
            continue
        if current_hash != policy['before_sha256'] or existing is None:
            conflicts.append({'kind': identity[0], 'id': policy['id'], 'field': '*', 'reason': 'resolution_preimage_mismatch'})
            continue
        revised = copy.deepcopy(existing)
        revised['document'].update(copy.deepcopy(policy['set']))
        if key(revised) != identity or strict_hash(revised) != policy['after_sha256']:
            raise ValueError('Resolution postimage or identity mismatch')
        result[identity] = revised
    for identity, row in accepted.items():
        if identity in resolved:
            continue
        target = row['document']
        if identity not in base:
            if identity in current:
                if not equal(current[identity], row):
                    conflicts.append({'kind': identity[0], 'id': target['_id'], 'field': '*', 'reason': 'insert_collision'})
                continue
            if identity[0] != 'kvn' or target.get('id') != target['_id'] or not target.get('old_id'):
                raise ValueError('Unverified inserted entity: ' + str(identity))
            result[identity] = copy.deepcopy(row)
            continue
        old = base[identity]['document']
        if identity not in current:
            conflicts.append({'kind': identity[0], 'id': target['_id'], 'field': '*', 'reason': 'missing_current'})
            continue
        current_doc = current[identity]['document']
        updated = result[identity]['document']
        for field, wanted in target.items():
            before = old.get(field, MISSING)
            actual = current_doc.get(field, MISSING)
            if field in ('_id', 'id') or equal(before, wanted) or equal(actual, wanted):
                continue
            # Export projections sometimes materialize absent image properties as null.
            if before is MISSING and wanted is None:
                continue
            if before is not MISSING and equal(actual, before):
                updated[field] = copy.deepcopy(wanted)
            elif (before is MISSING and field in MEDIA_FIELDS and actual is not MISSING
                  and equal(recovered_urls(actual), wanted)):
                updated[field] = copy.deepcopy(wanted)
            else:
                conflicts.append({'kind': identity[0], 'id': target['_id'], 'field': field,
                                  'reason': 'projection_omitted_before' if before is MISSING else 'concurrent_edit'})
    if exclude_demo:
        for identity, row in list(result.items()):
            doc = row['document']
            if identity[0] == 'news' and isinstance(doc.get('_id'), str) and doc['_id'] in DEMO_IDS:
                del result[identity]
    changes = []
    for identity in dict.fromkeys([*current, *result]):
        before, after = current.get(identity), result.get(identity)
        if strict_hash(before) != strict_hash(after):
            changes.append({'kind': identity[0], 'identity': identity[1],
                            'before': copy.deepcopy(before), 'after': copy.deepcopy(after),
                            'position': list(current).index(identity) if identity in current else None})
    return list(result.values()), changes, conflicts


def rollback(rows, changes):
    result = indexed(copy.deepcopy(rows))
    deleted = []
    for change in changes:
        identity = change['kind'], change['identity']
        actual = result.get(identity)
        if strict_hash(actual) != strict_hash(change['after']):
            raise ValueError('Rollback refuses modified entity: ' + str(identity))
        if change['before'] is None:
            result.pop(identity, None)
        elif change['after'] is None:
            deleted.append(change)
        else:
            result[identity] = copy.deepcopy(change['before'])
    output = list(result.values())
    for change in sorted(deleted, key=lambda c: c['position']):
        output.insert(change['position'], copy.deepcopy(change['before']))
    return output


def load_rows(path):
    return [row for line in path.read_text(encoding='utf-8-sig').splitlines()
            if (row := json.loads(line)).get('document') is not None]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True)
    parser.add_argument('--approved', type=Path, required=True)
    parser.add_argument('--current', type=Path, required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--write-copy', action='store_true')
    parser.add_argument('--resolutions', type=Path)
    parser.add_argument('--exclude-demo', action='store_true')
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=False)
    raw = {k: p.read_bytes() for k, p in [('base',args.base),('approved',args.approved),('current',args.current)]}
    rows = {k: [r for line in data.decode('utf-8-sig').splitlines() if (r := json.loads(line)).get('document') is not None] for k, data in raw.items()}
    base, approved, current = rows['base'], rows['approved'], rows['current']
    resolution_data = json.loads(args.resolutions.read_text(encoding='utf-8-sig')) if args.resolutions else {}
    input_hashes = {k: hashlib.sha256(v).hexdigest() for k, v in raw.items()}
    if resolution_data and resolution_data.get('input_hashes') != input_hashes:
        raise ValueError('Resolution policy input fingerprint mismatch')
    policies = resolution_data.get('resolutions', [])
    result, changes, conflicts = reconcile(base, approved, current, exclude_demo=args.exclude_demo, resolutions=policies)
    if strict_hash(rollback(result, changes)) != strict_hash(current):
        raise ValueError('Full rollback differs from original')
    _, repeated, _ = reconcile(base, approved, result, exclude_demo=args.exclude_demo, resolutions=policies)
    if repeated:
        raise ValueError('Repeat run is not idempotent')
    summary = {'status': 'conflicts' if conflicts else 'ready', 'dry_run': not args.write_copy,
               'input_hashes': input_hashes, 'resolution_policy_sha256': digest(args.resolutions) if args.resolutions else None,
               'current_rows': len(current), 'output_rows': len(result), 'changed_rows': len(changes),
               'inserted': sum(c['before'] is None for c in changes), 'removed': sum(c['after'] is None for c in changes),
               'conflicts': conflicts, 'rollback_exact': True, 'repeat_changes': 0}
    (args.out_dir/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if args.write_copy and not conflicts:
        if resolution_data:
            (args.out_dir/'resolution-audit.json').write_text(json.dumps(resolution_data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        out = args.out_dir/'release-copy.jsonl'
        out.write_text(''.join(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n' for r in result),encoding='utf-8')
        (args.out_dir/'rollback.json').write_text(json.dumps(changes,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        summary['output_sha256'] = digest(out)
        (args.out_dir/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({**summary,'conflicts':len(conflicts)},ensure_ascii=False))
    return 2 if conflicts else 0

if __name__ == '__main__':
    raise SystemExit(main())
