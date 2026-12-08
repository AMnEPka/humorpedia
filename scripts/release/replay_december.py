"""Replay 03–06 December repairs AFTER the 637952c data merge, on an isolated copy.

Without --apply/--verify, print the complete manifest without opening MongoDB.
Execute inside a dedicated rehearsal backend with DB_NAME=humorpedia_unified and
HUMORPEDIA_RELEASE_REHEARSAL=1. Never use this against the normal local backend.
Each application is previewed and immediately checked for a zero-change repeat.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit


DATABASE = 'humorpedia_unified'
BASE_MERGE = '637952c'
FINAL_VERIFY_EXCLUSIONS = {
    'remaining-protocols': 'Later unresolved/Astana details supersede selected guarded protocol fields.',
    'transfer-rosters': 'Annotated-rosters replaces selected source HTML and memberships.',
    'unresolved-links': 'Astana lineage and profiles supersede initial team identity expectations.',
    'membership-tags-initial': 'Final membership-tags verifies the same repair after all roster changes.',
}


def step(identity, module, commit, *, args=(), apply=(), files=(), fields=(),
         output=None, report_kind='summary', final_verify=True):
    return dict(id=identity, module=module, commit=commit, args=list(args),
                apply_args=list(apply), files=list(files), zero_fields=list(fields),
                output=output, report_kind=report_kind, final_verify=final_verify)


ARCHIVE_ZERO = ('source_documents', 'source_fields', 'derived_upserts', 'derived_removals', 'unresolved')


def archive(identity, package, commit, *, final_verify=True):
    return step(identity, 'repair_kvn_archive_facts', commit,
                args=('--package', '{repo}/' + package, '--report', '{report}'),
                apply=('--apply', '--backup-dir', '{directory}/backup'),
                files=(package,), fields=ARCHIVE_ZERO, final_verify=final_verify)


STEPS = [
    step('stars-spacing', 'fix_stars_news_spacing', '7ba9f4d',
         apply=('--apply-with-backup', '{backup}'),
         output=r'Полей к исправлению:\s*(\d+)', report_kind='text'),
    step('jury-links', 'link_kvn_jury_pages', 'f53750c',
         apply=('--apply-with-backup', '{backup}'),
         output=r'Страниц к изменению:\s*(\d+)', report_kind='text'),
    step('remaining-quotes', 'restore_remaining_archive_quotes', '3f7efd4',
         args=('--sql', '{sql}', '--expected-db', '{database}'),
         apply=('--apply-with-backup', '{backup}'),
         fields=('documents', 'fields'), report_kind='stdout-json'),
    archive('remaining-protocols', 'content/corrections/kvn-remaining-protocols-20261206.json',
            '3f7efd4', final_verify=False),
    step('first-league-note', 'fix_first_league_2018_team_note', '3f7efd4',
         args=('--expected-db', '{database}', '--report', '{report}'),
         apply=('--apply', '--backup', '{backup}'), fields=('fields_changed',), report_kind='object'),
    # Historical first pass precedes roster imports; preserves insertion order.
    step('membership-tags-initial', 'backfill_membership_tags', '3f7efd4',
         args=('--expected-db', '{database}', '--report', '{report}'),
         apply=('--apply', '--backup', '{backup}'), fields=('teams_changed', 'tags_added', 'tags_removed'),
         final_verify=False),
    step('transfer-rosters', 'transfer_team_rosters', '11f955f',
         args=('--database', '{database}'), apply=('--apply-with-backup', '{backup}'),
         files=('backend/data/roster_transfer_20261206.json',),
         output=r'требуют переноса\s+(\d+)', report_kind='text', final_verify=False),
    step('annotated-rosters', 'repair_annotated_rosters', 'c4a5c67',
         args=('--database', '{database}', '--report', '{report}'),
         apply=('--apply-with-backup', '{backup}'), files=('backend/data/annotated_rosters_20261206.json',),
         report_kind='teams'),
    step('vl-2026-semifinals', 'repair_kvn_protocols', '91b6509',
         args=('--key', 'vl-2026-semifinals', '--report', '{report}'), apply=('--apply',),
         files=('backend/data/kvn_protocols_2025_2026.json',),
         fields=(*ARCHIVE_ZERO, 'derived_seasons')),
    step('unresolved-links', 'repair_kvn_unresolved_20261206', '76a84f9',
         args=('--expected-db', '{database}', '--report', '{report}'), apply=('--apply',),
         files=('backend/data/kvn_unresolved_20261206.json',), fields=('new_cards', *ARCHIVE_ZERO),
         final_verify=False),
    step('ngu-1997', 'repair_ngu_1997_participation', '76a84f9',
         args=('--database', '{database}', '--report', '{report}'), apply=('--apply',),
         report_kind='list'),
    archive('unresolved-details', 'content/corrections/kvn-unresolved-protocol-details-20261206.json',
            '76a84f9'),
    step('astana-links', 'repair_kvn_unresolved_20261206', '048faef',
         args=('--expected-db', '{database}', '--config', '{repo}/backend/data/kvn_astana_lineups_20261206.json',
               '--report', '{report}'), apply=('--apply',),
         files=('backend/data/kvn_astana_lineups_20261206.json',), fields=('new_cards', *ARCHIVE_ZERO)),
    step('astana-profiles', 'repair_astana_profiles', '048faef',
         args=('--database', '{database}', '--report', '{report}'), apply=('--apply',),
         files=('backend/data/kvn_astana_profiles_20261206.json',), report_kind='list'),
    step('tatars-oul-profile', 'repair_kvn_lineup_profiles', '048faef',
         args=('--slug', '4-tatarina', '--revisions-only', '--report', '{report}'), apply=('--apply',),
         files=('backend/data/kvn_lineup_profiles.json', 'backend/data/kvn_profkom_team.json'),
         output=r'Правки документов:\s*(\d+)\. Новая карточка:\s*(\d+)\.', report_kind='profile'),
    archive('vul-semifinal-note', 'backend/data/vul_2007_semifinal_note.json', '048faef'),
    step('vl-archive-modules', 'restore_kvn_archive_modules', '530be0c',
         args=('{repo}/backend/data/vl_2009_archive_modules.json', '--expected-db', '{database}'),
         apply=('--apply-with-backup', '{backup}'), files=('backend/data/vl_2009_archive_modules.json',),
         fields=('documents', 'fields'), report_kind='stdout-json'),
    archive('vl-archive-protocols', 'backend/data/vl_2009_archive_protocols.json', '530be0c'),
    # Both roster migrations can add confirmed memberships. Backfill after them.
    step('membership-tags', 'backfill_membership_tags', '3f7efd4',
         args=('--expected-db', '{database}', '--report', '{report}'),
         apply=('--apply', '--backup', '{backup}'), fields=('teams_changed', 'tags_added', 'tags_removed')),
    step('team-publication-dates', 'restore_replayed_team_dates', 'release-rehearsal',
         args=('--report', '{report}'), apply=('--apply',), report_kind='object',
         fields=('teams_changed',), files=('backend/data/kvn_replay_publication_dates.json',)),
]


# These are prerequisites in the DECEMBER source snapshot, not a second replay
# over the merged database. Later packages deliberately invalidate old guards.
INCLUDED_BEFORE_MERGE = [
    {'stage': '03.12 archive facts → first-league quarterfinals → Kino merge',
     'modules': ['repair_kvn_archive_facts', 'merge_kvn_kino_team'],
     'packages': ['backend/data/kvn_archive_facts.json', 'backend/data/kvn_first_league_quarterfinals.json']},
    {'stage': '03.12 quarterfinal codes and stable protocol links',
     'modules': ['repair_kvn_quarterfinal_codes'], 'packages': []},
    {'stage': '03.12 VUL team catalog', 'modules': ['repair_vul_team_catalog'],
     'packages': ['backend/data/vul_team_catalog.json']},
    {'stage': '03.12 champion timelines and archived quotations',
     'modules': ['restore_kvn_archived_quotes'], 'packages': ['content/corrections/kvn-archived-quotes.json']},
    {'stage': '03.12 accepted achievements and rosters',
     'modules': [], 'packages': [], 'note': 'accepted editorial fields from the source snapshots; no standalone repair'},
]


def execution_guard(environment):
    if environment.get('HUMORPEDIA_RELEASE_REHEARSAL') != '1':
        raise ValueError('Execution requires HUMORPEDIA_RELEASE_REHEARSAL=1 in the isolated backend')
    if environment.get('DB_NAME') != DATABASE:
        raise ValueError(f'Execution requires DB_NAME={DATABASE}; never inherit the primary database')
    # The primary database has the SAME name. The dedicated network hostname,
    # an explicit URL and no fallback are required independently of the flag.
    uri = environment.get('MONGO_URL', '')
    parsed = urlsplit(uri)
    if parsed.scheme != 'mongodb' or parsed.hostname != 'labmongo' or parsed.port not in (None, 27017):
        raise ValueError('Execution requires explicit MONGO_URL for the isolated labmongo:27017; fallback is forbidden')


def command(spec, repository, directory, mode, sql):
    values = dict(repo=str(repository), directory=str(directory), database=DATABASE, sql=str(sql),
                  report=str(directory / f'{mode}.json'), backup=str(directory / 'before.json'))
    arguments = spec['args'] + (spec['apply_args'] if mode == 'apply' else [])
    return [sys.executable, '-m', 'scripts.' + spec['module'], *[arg.format(**values) for arg in arguments]]


def assess(spec, stdout, report, *, verify):
    """A zero process exit is insufficient: several legacy repairs report conflicts with exit 0."""
    kind = spec['report_kind']
    if kind in ('text', 'profile'):
        matches = re.search(spec['output'], stdout)
        if matches is None:
            raise ValueError(f'{spec["id"]}: expected repair counters missing from stdout')
        if verify and (any(int(value) for value in matches.groups())
                       or (kind == 'profile' and 'Импорт состава НГУ:' in stdout)):
            raise ValueError(f'{spec["id"]}: repeated plan is not empty')
        return
    if kind == 'stdout-json':
        parsed = [json.loads(line) for line in stdout.splitlines() if line.strip().startswith('{')]
        if not parsed:
            raise ValueError(f'{spec["id"]}: no JSON summary in stdout')
        payload = parsed[-1]
    else:
        payload = json.loads(report.read_text(encoding='utf-8'))
    if kind in ('list', 'teams'):
        entries = payload if kind == 'list' else payload['teams']
        if not isinstance(entries, list) or (verify and entries):
            raise ValueError(f'{spec["id"]}: repeated plan is not empty or has invalid format')
        return
    if payload.get('unresolved') or payload.get('conflicts'):
        raise ValueError(f'{spec["id"]}: unresolved/conflicts in report')
    summary = payload['summary'] if kind == 'summary' else payload
    for field in spec['zero_fields']:
        if field not in summary or not isinstance(summary[field], int):
            raise ValueError(f'{spec["id"]}: missing numeric counter {field}')
        if (field == 'unresolved' or verify) and summary[field] != 0:
            raise ValueError(f'{spec["id"]}: {field}={summary[field]}')


def manifest(repository):
    files = {f'backend/scripts/{spec["module"]}.py' for spec in STEPS}
    files.update(path for spec in STEPS for path in spec['files'])
    return {'database': DATABASE, 'starts_after_data_merge': BASE_MERGE,
            'source_heads': {'november': '6df8315', 'december': '0735754'},
            'included_before_merge': INCLUDED_BEFORE_MERGE, 'steps': STEPS,
            'final_verify_exclusions': FINAL_VERIFY_EXCLUSIONS,
            'code_only': ['public search and content tab', 'tag pages and collapse',
                          'catalog sorting', 'people role reset', 'editor schema and roster layout',
                          '4401682 recommendation covers, exclusions and global-pin support (no pin was set)'],
            'external_input': 'idemsku8_modx2.sql for remaining-quotes',
            'sha256': {path: hashlib.sha256((repository / path).read_bytes()).hexdigest()
                       for path in sorted(files)}}


def run(args):
    repository = args.repository_root.resolve()
    plan = manifest(repository)
    if not args.apply and not args.verify:
        # Plan mode also runs in Windows consoles using cp1251.
        print(json.dumps(plan, ensure_ascii=True, indent=2))
        return
    execution_guard(os.environ)
    if not args.report_dir or not args.sql.is_file():
        raise ValueError('Execution requires a new --report-dir and the verified --sql source dump')
    selected = STEPS
    if args.start_at:
        selected = STEPS[next(i for i, spec in enumerate(STEPS) if spec['id'] == args.start_at):]
    if args.verify:
        selected = [spec for spec in selected if spec['final_verify']]
    backend = (args.backend_root or repository / 'backend').resolve()
    if not (backend / 'utils/database.py').is_file():
        raise ValueError(f'Backend root does not contain utils/database.py: {backend}')
    for path, expected in plan['sha256'].items():
        if path.startswith('backend/'):
            actual = hashlib.sha256((backend / path.removeprefix('backend/')).read_bytes()).hexdigest()
            if actual != expected:
                raise ValueError(f'Runtime backend differs from reviewed repository: {path}')
    args.report_dir.mkdir(parents=True, exist_ok=False)
    summary = {'mode': 'apply' if args.apply else 'verify', 'status': 'running', 'steps': [],
               'manifest': plan, 'sql_sha256': hashlib.sha256(args.sql.read_bytes()).hexdigest()}
    output = args.report_dir / 'run.json'

    def save():
        output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    save()
    try:
        for spec in selected:
            directory = args.report_dir / spec['id']
            directory.mkdir()
            entry = {'id': spec['id'], 'status': 'running', 'commands': []}
            summary['steps'].append(entry)
            for mode in (('preview', 'apply', 'verify') if args.apply else ('verify',)):
                execution_guard(os.environ)
                argv = command(spec, repository, directory, mode, args.sql.resolve())
                entry['commands'].append(argv)
                save()
                print(f'{spec["id"]}: {mode}', flush=True)
                result = subprocess.run(argv, cwd=backend, env={**os.environ, 'PYTHONIOENCODING': 'utf-8',
                                                              'PYTHONDONTWRITEBYTECODE': '1'},
                                        capture_output=True, text=True, encoding='utf-8')
                (directory / f'{mode}.stdout.txt').write_text(result.stdout, encoding='utf-8')
                (directory / f'{mode}.stderr.txt').write_text(result.stderr, encoding='utf-8')
                if result.returncode:
                    raise RuntimeError(f'{spec["id"]}/{mode} exited {result.returncode}; see {directory}')
                assess(spec, result.stdout, directory / f'{mode}.json', verify=mode == 'verify')
            entry['status'] = 'verified'
            save()
        summary['status'] = 'verified'
    except Exception as exc:
        summary.update(status='blocked', error=str(exc))
        raise
    finally:
        save()
    print(str(output), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository-root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--backend-root', type=Path)
    parser.add_argument('--report-dir', type=Path)
    parser.add_argument('--sql', type=Path, default=Path('/app/backups/idemsku8_modx2.sql'))
    parser.add_argument('--start-at', choices=[spec['id'] for spec in STEPS])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--verify', action='store_true', help='Check final compatible packages, without writing DB')
    run(parser.parse_args())
