"""Retain approved legacy game tables in an offline copy; change titles only."""
import argparse
import copy
import hashlib
import json
from pathlib import Path

from reconcile_copy import digest, indexed, load_rows, rollback, strict_hash
from prepare_team_links import journal

ARCHIVE_TITLE = 'Архивные результаты'


def prepare(rows, audit):
    indexed(rows)  # Reject ambiguous document identities before editing.
    result = copy.deepcopy(rows)
    teams = {row['document']['_id']: row['document'] for row in result if row['kind'] == 'teams'}
    seen = set()
    changed = 0
    for item in audit['proposed_archives']:
        identity = (item['team_id'], item['module_index'])
        if identity in seen:
            raise ValueError('Duplicate archive module')
        seen.add(identity)
        team = teams.get(item['team_id'])
        if not team or team.get('slug') != item['team_slug'] or team.get('status') != item['team_status']:
            raise ValueError('Reviewed team identity or status changed')
        index = item['module_index']
        if not isinstance(index, int) or isinstance(index, bool) or index < 0 or index >= len(team.get('modules', [])):
            raise ValueError('Reviewed module position changed')
        module = team['modules'][index]
        data = module.get('data') or {}
        if (module.get('id') != item['module_id'] or module.get('type') != 'text_block'
                or hashlib.sha256(data.get('content', '').encode('utf-8')).hexdigest() != item['content_sha256']):
            raise ValueError('Reviewed module identity or content changed')
        if data.get('title') == ARCHIVE_TITLE:
            continue
        if data.get('title') != item['title'] or not item['title'].strip().lower().startswith('список игр команды'):
            raise ValueError('Reviewed module title changed')
        data['title'] = ARCHIVE_TITLE
        changed += 1
    return result, changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--current', type=Path, required=True)
    parser.add_argument('--audit', type=Path, required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    args = parser.parse_args()
    audit = json.loads(args.audit.read_text(encoding='utf-8'))
    if digest(args.current) != audit['source_sha256']:
        raise ValueError('Audit does not describe this exact input copy')
    if len(audit['proposed_archives']) != 23:
        raise ValueError('Approval covers exactly 23 archived modules')
    rows = load_rows(args.current)
    output, changed = prepare(rows, audit)
    repeated, repeat_changes = prepare(output, audit)
    if repeat_changes or strict_hash(output) != strict_hash(repeated):
        raise ValueError('Archive preparation is not idempotent')
    changes = journal(rows, output)
    if changed != 23 or len(changes) != 23:
        raise ValueError('Expected exactly 23 changed team documents')
    if strict_hash(rollback(output, changes)) != strict_hash(rows):
        raise ValueError('Strict rollback failed')
    args.out_dir.mkdir(parents=True, exist_ok=False)
    target = args.out_dir / 'release-copy.jsonl'
    target.write_text(''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in output), encoding='utf-8')
    (args.out_dir / 'rollback.json').write_text(json.dumps(changes, ensure_ascii=False, indent=2), encoding='utf-8')
    summary = {'source_sha256': digest(args.current), 'audit_sha256': digest(args.audit),
               'output_sha256': digest(target), 'rows': len(output), 'changed_rows': len(changes),
               'archive_modules': changed, 'title': ARCHIVE_TITLE, 'repeat_changes': 0,
               'rollback_exact': True, 'approval': 'User approved 23 archives on 2026-11-07; season statuses unchanged'}
    (args.out_dir / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
