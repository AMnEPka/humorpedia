#!/usr/bin/env bash
# Target-only restore, before any backend process is started.
set -Eeuo pipefail
umask 077
cd /home/deploy/humorpedia-test
MODE=${1:-}
[[ $MODE == --approved-new-target || $MODE == --verify-restored-target ]] || { echo 'Usage: sudo bash restore-target.sh --approved-new-target|--verify-restored-target /absolute/export-dir' >&2; exit 1; }
EXPORT=${2:?Specify exported data directory}
[[ $EUID == 0 ]] || { echo 'Run as root on the VPS' >&2; exit 1; }
[[ $EXPORT == /* && -f $EXPORT/manifest.json && ! -e $EXPORT/.incomplete ]] || { echo 'Incomplete/invalid export' >&2; exit 1; }
dc() { docker compose --env-file .env -f compose.yml "$@"; }
if dc ps --status running --services | grep -Eq '^(backend|frontend)$'; then
    echo 'Backend/frontend must not be running during the initial restore' >&2; exit 1
fi
python3 - "$EXPORT" <<'PY'
import hashlib, json, sys, tarfile
from pathlib import Path, PurePosixPath
root = Path(sys.argv[1])
manifest = json.loads((root / 'manifest.json').read_text())
if manifest.get('stable') is not True:
    raise SystemExit('Source fingerprints did not match')
for name in ('database.archive.gz', 'media.tar.gz'):
    digest = hashlib.file_digest((root / name).open('rb'), 'sha256').hexdigest()
    if digest != manifest['archives'][name]:
        raise SystemExit('Archive hash mismatch: ' + name)
# Reject unsafe members before any target data is imported.
with tarfile.open(root / 'media.tar.gz', 'r:gz') as archive:
    for item in archive:
        path = PurePosixPath(item.name)
        allowed = path.parts[:1] in [('uploads',), ('images',)] or path.parts[:3] == ('media', 'imported', 'images')
        if path.is_absolute() or '..' in path.parts or not allowed or not (item.isdir() or item.isfile()):
            raise SystemExit('Unsafe media archive member')
PY
dc config --quiet
if [[ $MODE == --approved-new-target ]]; then
dc up -d mongodb
for attempt in $(seq 1 60); do
    status=$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$(dc ps -q mongodb)")
    [[ $status == healthy ]] && break
    sleep 2
done
[[ $status == healthy ]] || { echo 'MongoDB did not become healthy' >&2; exit 1; }
dc exec -T mongodb sh -c 'exec mongosh --quiet --host 127.0.0.1 --username "$MONGO_APP_USER" --password "$MONGO_APP_PASSWORD" --authenticationDatabase "$MONGO_INITDB_DATABASE" --eval '\''const d=db.getSiblingDB(process.env.MONGO_INITDB_DATABASE); if(d.getCollectionNames().filter(n=>!n.startsWith("system.")).length) {quit(42)}'\'''
# No --drop and no admin database import: the freshly generated target users survive.
dc exec -T mongodb sh -c 'exec mongorestore --host 127.0.0.1 --username "$MONGO_INITDB_ROOT_USERNAME" --password "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin --nsInclude "$MONGO_INITDB_DATABASE.*" --numParallelCollections=1 --numInsertionWorkersPerCollection=1 --stopOnError --archive --gzip' < "$EXPORT/database.archive.gz"
tar --no-same-owner --no-same-permissions --transform='s,^media/imported/images,imported-images,' -xzf "$EXPORT/media.tar.gz" -C data
else
    dc ps --status running --services | grep -qx mongodb || { echo 'Restored target MongoDB must already be running' >&2; exit 1; }
fi
# This one-off Python process never imports server.py or starts its lifespan/scheduler.
# DAC_READ_SEARCH is limited to this reader: /snapshot is a deploy-owned 0700 directory.
dc run --rm --no-deps --cap-add DAC_READ_SEARCH --entrypoint python \
    -v "$PWD/verify-target.py:/tmp/verify-target.py:ro" \
    -v "$EXPORT:/snapshot:ro" backend /tmp/verify-target.py
# Only after exact DB/media comparison may the isolated target copy be changed.
dc exec -T mongodb sh -c 'exec mongosh --quiet --host 127.0.0.1 --username "$MONGO_APP_USER" --password "$MONGO_APP_PASSWORD" --authenticationDatabase "$MONGO_INITDB_DATABASE" --eval '\''const d=db.getSiblingDB(process.env.MONGO_INITDB_DATABASE); const r=d.site_settings.updateMany({_id:/^source_import_/},{$set:{enabled:false},$unset:{lease_token:"",lease_until:""}}); print(JSON.stringify({disabledSchedules:r.matchedCount})); if(d.site_settings.countDocuments({_id:/^source_import_/,enabled:true})) quit(43)'\'''
echo 'Target data verified; source import schedules disabled. Backend is still stopped.'
