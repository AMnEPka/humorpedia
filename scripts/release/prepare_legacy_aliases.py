"""Restore exact source URL aliases in a guarded offline release copy."""
import argparse
import copy
import json
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote, urlsplit
from reconcile_copy import load_rows, indexed, normalized, strict_hash, rollback, digest


def lookup_path(value):
    path = unquote(urlsplit(value).path).rstrip('/') or '/'
    if not path.startswith('/') or '\\' in path or any(ord(c) < 32 for c in path):
        raise ValueError('Invalid legacy path')
    return path


def prepare(rows, registry, builders):
    result = copy.deepcopy(rows)
    targets = {}
    aliases = defaultdict(set)
    for row in result:
        kind, doc = row['kind'], row['document']
        if kind not in builders:
            continue
        target = builders[kind](doc)
        identity = (kind, str(doc['_id']))
        for old in doc.get('old_urls') or []:
            aliases[lookup_path(old)].add(identity)
        if doc.get('status') in ('draft', 'published'):
            if target in targets:
                raise ValueError('Ambiguous canonical target')
            targets[target] = row
    additions = []
    for item in registry['legacy']:
        if item['disposition'] != 'preserved' or item['status'] != 301:
            continue
        old = lookup_path(item['uri'])
        target = item['location']
        if old == lookup_path(target):
            continue  # Canonical trailing-slash normalization needs no stored alias.
        if target not in targets:
            raise ValueError('Missing canonical target: ' + target)
        row = targets[target]
        kind, doc = row['kind'], row['document']
        identity = (kind, str(doc['_id']))
        if aliases[old] - {identity}:
            raise ValueError('Legacy alias belongs to another document: ' + old)
        existing = doc.get('old_urls') or []
        if old in existing:
            continue
        if normalized(doc.get('old_id')) != item['old_id'] and identity not in aliases[old]:
            raise ValueError('Source identity cannot justify alias: ' + old)
        doc['old_urls'] = [*existing, old]
        aliases[old].add(identity)
        additions.append({'kind': kind, 'id': doc['_id'], 'old_id': item['old_id'],
                          'alias': old, 'source_uri': item['uri'], 'canonical': target})
    return result, additions


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
    from services.link_resolver import URL_BUILDERS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--current', type=Path, required=True)
    parser.add_argument('--registry', type=Path, required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    args = parser.parse_args()
    registry = json.loads(args.registry.read_text(encoding='utf-8'))
    if registry['source_hashes']['copy'] != digest(args.current):
        raise ValueError('Registry does not describe this exact input copy')
    rows = load_rows(args.current)
    result, additions = prepare(rows, registry, URL_BUILDERS)
    repeated, extra = prepare(result, registry, URL_BUILDERS)
    if extra or strict_hash(repeated) != strict_hash(result):
        raise ValueError('Alias preparation is not idempotent')
    changes = []
    for position, (before, after) in enumerate(zip(rows, result)):
        if strict_hash(before) != strict_hash(after):
            identity = next(iter(indexed([before])))
            changes.append({'kind': identity[0], 'identity': identity[1],
                            'before': before, 'after': after, 'position': position})
    if strict_hash(rollback(result, changes)) != strict_hash(rows):
        raise ValueError('Rollback differs from exact input')
    args.out_dir.mkdir(parents=True, exist_ok=False)
    output = args.out_dir / 'release-copy.jsonl'
    output.write_text(''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in result), encoding='utf-8')
    (args.out_dir / 'rollback.json').write_text(json.dumps(changes, ensure_ascii=False, indent=2), encoding='utf-8')
    summary = {'source_sha256': digest(args.current), 'registry_sha256': digest(args.registry),
               'output_sha256': digest(output), 'rows': len(result), 'changed_rows': len(changes),
               'added_aliases': len(additions), 'repeat_changes': 0, 'rollback_exact': True,
               'additions': additions}
    (args.out_dir / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in summary.items() if key != 'additions'}))


if __name__ == '__main__':
    main()
