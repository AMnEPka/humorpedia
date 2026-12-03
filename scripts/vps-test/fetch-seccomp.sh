#!/usr/bin/env bash
# Download the official Moby profile, preserving every rule except two allowed syscalls.
set -Eeuo pipefail
cd /home/deploy/humorpedia-test
[[ $EUID == 0 ]] || { echo 'Run as root on the VPS' >&2; exit 1; }
[[ ! -e seccomp-mongo.json ]] || { echo 'Existing seccomp profile preserved; inspect it before replacement' >&2; exit 1; }
base=https://raw.githubusercontent.com/moby/profiles/main
curl --fail --silent --show-error --location "$base/seccomp/default.json" -o seccomp-moby-original.json
curl --fail --silent --show-error --location "$base/LICENSE" -o seccomp-moby-LICENSE
python3 - <<'PY'
import hashlib, json
from datetime import datetime, timezone
from pathlib import Path
original = Path('seccomp-moby-original.json').read_bytes()
profile = json.loads(original)
if profile.get('defaultAction') != 'SCMP_ACT_ERRNO' or profile.get('defaultErrnoRet', 1) != 1:
    raise SystemExit('Upstream default policy changed; review before use')
blocked = {'rseq', 'socketcall'}
removed = set()
rules = []
for rule in profile['syscalls']:
    if rule.get('action') == 'SCMP_ACT_ALLOW':
        removed.update(set(rule['names']) & blocked)
        rule['names'] = [name for name in rule['names'] if name not in blocked]
    if rule['names']:
        rules.append(rule)
if removed != blocked:
    raise SystemExit('Expected upstream allow rules are missing; review before use')
profile['syscalls'] = rules
target = json.dumps(profile, indent=2) + '\n'
Path('seccomp-mongo.json').write_text(target)
metadata = {
    'source': 'https://raw.githubusercontent.com/moby/profiles/main/seccomp/default.json',
    'license': 'https://raw.githubusercontent.com/moby/profiles/main/LICENSE',
    'fetchedAt': datetime.now(timezone.utc).isoformat(),
    'sourceSha256': hashlib.sha256(original).hexdigest(),
    'profileSha256': hashlib.sha256(target.encode()).hexdigest(),
    'change': 'Remove rseq and socketcall from SCMP_ACT_ALLOW; preserve default EPERM and other rules.',
}
Path('seccomp-source.json').write_text(json.dumps(metadata, indent=2) + '\n')
PY
chmod 0644 seccomp-mongo.json seccomp-moby-original.json seccomp-moby-LICENSE seccomp-source.json
echo 'Official Moby seccomp profile installed with rseq/socketcall removed from allow rules.'
