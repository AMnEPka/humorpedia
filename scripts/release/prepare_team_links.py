"""Repair reviewed season team references in an offline copy, with exact rollback."""
import argparse
import copy
import json
import sys
from collections import defaultdict
from pathlib import Path
from reconcile_copy import load_rows, indexed, key, normalized, strict_hash, rollback, digest


def at(document, path):
    value = document
    for part in path:
        value = value[part]
    return value


def preserve_raw(previous, value):
    """Retain original EJSON representation for every unchanged value."""
    if normalized(previous) == value:
        return copy.deepcopy(previous)
    if isinstance(previous, dict) and isinstance(value, dict):
        return {k: preserve_raw(previous.get(k), v) for k, v in value.items()}
    if isinstance(previous, list) and isinstance(value, list) and len(previous) == len(value):
        return [preserve_raw(a, b) for a, b in zip(previous, value)]
    return copy.deepcopy(value)


def prepare(rows, policy, rebuild, legacy_projection):
    result = copy.deepcopy(rows)
    by_kind = defaultdict(dict)
    for row in result:
        by_kind[row['kind']][str(normalized(row['document']['_id']))] = row['document']
    team_slugs = defaultdict(list)
    for team in by_kind['teams'].values():
        if not team.get('show_id'):
            team_slugs[team.get('slug')].append(team)
    before_seasons = {}
    repairs = []
    for item in policy['candidates']:
        if item.get('protected'):
            raise ValueError('Protected reference cannot be repaired')
        season = by_kind['seasons'][item['season_id']]
        page = by_kind['kvn'][item['linked_kvn_id']]
        target = by_kind['teams'][item['target_team_id']]
        wrong = by_kind['teams'][item['before_team_id']]
        if season.get('status') != item['expected_status'] or page.get('status') != item['expected_status']:
            raise ValueError('Publication status guard failed')
        if season.get('page_id') not in (None, page['_id'], page.get('id')):
            raise ValueError('Linked page identity changed')
        if season.get('_projection') or page.get('_season_write_claim'):
            raise ValueError('Active projection/claim requires explicit resolution')
        if len(team_slugs[item['slug']]) != 1 or target.get('slug') != item['slug'] or wrong.get('slug') == item['slug']:
            raise ValueError('Team identity is ambiguous')
        reference = at(season, item['path'])
        page_reference = at(page, item['kvn_path'])
        if reference.get('slug') != item['slug'] or reference.get('name') != item['name']:
            raise ValueError('Canonical reference text changed')
        if page_reference.get('team_slug') != item['slug'] or page_reference.get('team_name') != item['name']:
            raise ValueError('Legacy reference text changed')
        triples = [(reference, 'team_id', item['before_team_id']),
                   (reference, 'legacy_team_id', item['before_legacy_team_id']),
                   (page_reference, 'team_id', item['expected_page_team_id'])]
        values = [obj.get(field) for obj, field, _ in triples]
        if all(value == item['target_team_id'] for value in values):
            continue
        if any(obj.get(field) != before for obj, field, before in triples):
            raise ValueError('Reference preimage changed or is partially patched')
        before_seasons.setdefault(item['season_id'], copy.deepcopy(season))
        for obj, field, _ in triples:
            obj[field] = item['target_team_id']
        repairs.append(item)

    original_parts = by_kind['participations']
    replacements, deletions, additions = {}, set(), []
    for season_id, before in before_seasons.items():
        after = by_kind['seasons'][season_id]
        before_generated = {str(d['_id']): d for d in rebuild(normalized(before)) if d['kind'] in ('season', 'game')}
        after_generated = {str(d['_id']): d for d in rebuild(normalized(after)) if d['kind'] in ('season', 'game')}
        for identity in sorted(before_generated.keys() | after_generated.keys()):
            expected, desired = before_generated.get(identity), after_generated.get(identity)
            if expected == desired:
                continue
            actual = original_parts.get(identity)
            if expected is None:
                if actual is not None:
                    raise ValueError('Derived insertion collision: ' + identity)
                additions.append({'kind': 'participations', 'document': desired})
                continue
            if actual is None or normalized(actual) != expected:
                raise ValueError('Derived preimage differs from canonical source: ' + identity)
            if desired is None:
                deletions.add(identity)
            else:
                replacements[identity] = preserve_raw(actual, desired)
        projected = legacy_projection(normalized(after))
        for item in repairs:
            if item['season_id'] == season_id:
                projected_ref = at(projected, item['kvn_path'][1:])
                if projected_ref.get('team_id') != item['target_team_id']:
                    raise ValueError('Canonical-to-legacy round trip restored the wrong ID')
    output = []
    for row in result:
        identity = str(normalized(row['document']['_id']))
        if row['kind'] == 'participations':
            if identity in deletions:
                continue
            if identity in replacements:
                row['document'] = replacements[identity]
        output.append(row)
    output.extend(additions)
    # Every affected derived season/game row must match the canonical truth,
    # including on repeated input. Role rows deliberately keep their authority.
    for season_id in {item['season_id'] for item in policy['candidates']}:
        expected = {str(d['_id']): d for d in rebuild(normalized(by_kind['seasons'][season_id]))
                    if d['kind'] in ('season', 'game')}
        actual = {str(normalized(r['document']['_id'])): normalized(r['document']) for r in output
                  if r['kind'] == 'participations' and r['document'].get('season_id') == season_id
                  and r['document'].get('kind') in ('season', 'game')}
        if actual != expected:
            raise ValueError('Affected derived rows are inconsistent: ' + season_id)
    return output, {'repaired_references': len(repairs), 'affected_seasons': len(before_seasons),
                    'derived_updated': len(replacements), 'derived_deleted': len(deletions),
                    'derived_inserted': len(additions), 'roles_changed': 0}


def journal(before, after):
    left, right = indexed(before), indexed(after)
    positions = {key(row): index for index, row in enumerate(before)}
    return [{'kind': identity[0], 'identity': identity[1], 'before': left.get(identity),
             'after': right.get(identity), 'position': positions.get(identity, len(before))}
            for identity in sorted(left.keys() | right.keys())
            if strict_hash(left.get(identity)) != strict_hash(right.get(identity))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--current', type=Path, required=True)
    parser.add_argument('--policy', type=Path, required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    args = parser.parse_args()
    policy = json.loads(args.policy.read_text(encoding='utf-8'))
    if digest(args.current) != policy['source_sha256']:
        raise ValueError('Policy does not describe this exact input copy')
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))
    from services.competitions import build_participations, season_to_legacy
    rows = load_rows(args.current)
    docs = {(r['kind'], str(normalized(r['document']['_id']))): r['document'] for r in rows}
    for item in policy['candidates']:
        evidence = item['provenance']
        if evidence.get('manual_override_fields'):
            raise ValueError('Manual resolution requires separate approval')
        for kind, identity, field in (
            ('seasons', item['season_id'], 'season_document_sha256'),
            ('kvn', item['linked_kvn_id'], 'linked_kvn_document_sha256'),
            ('teams', item['target_team_id'], 'target_team_document_sha256'),
            ('teams', item['before_team_id'], 'before_team_document_sha256'),
            ('participations', item['participation_id'], 'participation_document_sha256')):
            if strict_hash(docs[kind, identity]) != evidence[field]:
                raise ValueError('Reviewed document preimage changed: ' + kind + '/' + identity)
    output, counts = prepare(rows, policy, build_participations, season_to_legacy)
    repeated, repeated_counts = prepare(output, policy, build_participations, season_to_legacy)
    if repeated_counts['repaired_references'] or strict_hash(output) != strict_hash(repeated):
        raise ValueError('Repair is not idempotent')
    changes = journal(rows, output)
    if strict_hash(rollback(output, changes)) != strict_hash(rows):
        raise ValueError('Strict rollback failed')
    args.out_dir.mkdir(parents=True, exist_ok=False)
    target = args.out_dir / 'release-copy.jsonl'
    target.write_text(''.join(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n' for row in output), encoding='utf-8')
    (args.out_dir / 'rollback.json').write_text(json.dumps(changes, ensure_ascii=False, indent=2), encoding='utf-8')
    summary = {'source_sha256': digest(args.current), 'policy_sha256': digest(args.policy),
               'output_sha256': digest(target), 'rows': len(output), 'changed_rows': len(changes),
               **counts, 'repeat_changes': 0, 'rollback_exact': True}
    (args.out_dir / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary))


if __name__ == '__main__':
    main()
