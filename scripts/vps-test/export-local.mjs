// Read-only Docker exec; all output files are on the host, never in containers.
import { spawn } from 'node:child_process';
import { createReadStream, createWriteStream } from 'node:fs';
import { mkdir, writeFile, unlink } from 'node:fs/promises';
import { resolve, join } from 'node:path';
import { createHash } from 'node:crypto';
import { pipeline } from 'node:stream/promises';

const output = process.argv[2];
if (!output) throw new Error('Usage: node scripts/vps-test/export-local.mjs NEW_OUTPUT_DIRECTORY');
const root = resolve(output);
await mkdir(root, { recursive: false, mode: 0o700 });
await writeFile(join(root, '.incomplete'), 'Read-only export is not yet verified.\n', { mode: 0o600 });

function docker(args) {
  const child = spawn('docker', ['compose', 'exec', '-T', ...args], {
    stdio: ['ignore', 'pipe', 'inherit'], windowsHide: true,
  });
  const finished = new Promise((yes, no) => {
    child.once('error', no);
    child.once('close', (code, signal) => code === 0 ? yes() : no(new Error(`Docker exec failed (${code ?? signal})`)));
  });
  // Attach immediately so an early process failure cannot become unhandled.
  finished.catch(() => {});
  return { child, finished };
}

async function capture(args) {
  const { child, finished } = docker(args);
  const chunks = [];
  for await (const chunk of child.stdout) chunks.push(chunk);
  await finished;
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}

async function stream(args, filename) {
  const { child, finished } = docker(args);
  try {
    await pipeline(child.stdout, createWriteStream(join(root, filename), { flags: 'wx', mode: 0o600 }));
    await finished;
  } catch (error) {
    child.kill();
    await finished.catch(() => {});
    throw error;
  }
}

const dbManifest = String.raw`
import hashlib, json, os
from pymongo import MongoClient
from bson.json_util import dumps, CANONICAL_JSON_OPTIONS
from utils.database import _build_mongo_url_from_parts
client = MongoClient(os.environ.get('MONGO_URL') or _build_mongo_url_from_parts(), serverSelectionTimeoutMS=10000)
database = client[os.environ.get('DB_NAME', 'humorpedia')]
result = {}
for name in sorted(database.list_collection_names()):
    if name.startswith('system.'):
        continue
    digest, count = hashlib.sha256(), 0
    for document in database[name].find().sort('_id', 1).batch_size(200):
        digest.update(dumps(document, json_options=CANONICAL_JSON_OPTIONS, sort_keys=True, separators=(',', ':')).encode())
        digest.update(b'\n')
        count += 1
    result[name] = {'count': count, 'sha256': digest.hexdigest()}
client.close()
print(json.dumps(result, sort_keys=True, separators=(',', ':')))
`;

const mediaManifest = String.raw`
import hashlib, json, os, stat
from pathlib import Path
result = {}
for relative in ('uploads', 'images', 'media/imported/images'):
    base = Path('/app') / relative
    if not base.is_dir():
        raise SystemExit('Missing media root: ' + relative)
    for directory, dirs, files in os.walk(base, followlinks=False):
        for name in sorted(dirs + files):
            path = Path(directory) / name
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise SystemExit('Unsupported media entry: ' + str(path.relative_to('/app')))
            if stat.S_ISREG(mode):
                digest = hashlib.sha256()
                with path.open('rb') as source:
                    for chunk in iter(lambda: source.read(1024 * 1024), b''):
                        digest.update(chunk)
                result[str(path.relative_to('/app'))] = {'bytes': path.stat().st_size, 'sha256': digest.hexdigest()}
print(json.dumps(result, sort_keys=True, separators=(',', ':')))
`;

async function manifests(label) {
  // Sequential reads avoid an unnecessary load burst on the active local stack.
  const db = await capture(['backend', 'python', '-c', dbManifest]);
  const media = await capture(['backend', 'python', '-c', mediaManifest]);
  const value = { db, media };
  await writeFile(join(root, `${label}.json`), JSON.stringify(value, null, 2) + '\n', { mode: 0o600 });
  return value;
}

console.log('Reading source collection and media fingerprints (no writes/locks/stops).');
const startedAt = new Date().toISOString();
const before = await manifests('before');
await stream(['mongodb', 'sh', '-c', 'exec mongodump --host 127.0.0.1 --username "$MONGO_INITDB_ROOT_USERNAME" --password "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin --db "$MONGO_INITDB_DATABASE" --numParallelCollections=1 --archive --gzip'], 'database.archive.gz');
await stream(['backend', 'tar', '--numeric-owner', '-czf', '-', '-C', '/app', 'uploads', 'images', 'media/imported/images'], 'media.tar.gz');
const after = await manifests('after');
const stable = JSON.stringify(before) === JSON.stringify(after);
const archives = {};
for (const name of ['database.archive.gz', 'media.tar.gz']) {
  const digest = createHash('sha256');
  for await (const chunk of createReadStream(join(root, name))) digest.update(chunk);
  archives[name] = digest.digest('hex');
}
const result = {
  startedAt, completedAt: new Date().toISOString(), stable, archives,
  collections: Object.keys(after.db).length,
  documents: Object.values(after.db).reduce((sum, item) => sum + item.count, 0),
  mediaFiles: Object.keys(after.media).length,
  limitation: 'Standalone MongoDB without locks/oplog: before/after fingerprints detect observed changes, but do not guarantee a cross-collection atomic snapshot or detect changes reverted between reads.',
};
await writeFile(join(root, 'manifest.json'), JSON.stringify(result, null, 2) + '\n', { mode: 0o600 });
if (!stable) throw new Error('Source changed during export; archives remain marked .incomplete. Inspect before.json/after.json and repeat into a NEW directory.');
await unlink(join(root, '.incomplete'));
console.log(`Verified export: ${result.collections} collections, ${result.documents} documents, ${result.mediaFiles} media files. No atomicity guarantee across collections.`);
