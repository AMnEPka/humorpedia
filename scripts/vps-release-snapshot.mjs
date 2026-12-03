// Package current working sources, including untracked runtime files, without touching live Docker.
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFileSync } from 'node:child_process';

const root = process.cwd();
const target = path.resolve(process.argv[2] || '');
const backupRoot = path.join(root, 'backups', 'vps-release-20261107');
if (!process.argv[2] || !target.startsWith(backupRoot + path.sep)) throw new Error('Use a new directory under protected backups/vps-release-20261107');
await fs.mkdir(target, { recursive: false });
const git = (...args) => execFileSync('git', args, { cwd: root, encoding: 'utf8' });
const files = [...new Set(git('ls-files', '-z', '-c', '-o', '--exclude-standard', '--', 'backend', 'frontend').split('\0').filter(Boolean))].sort().filter(file => {
  if (/(^|\/)(\.env[^/]*|private|backups?|uploads|media|images|node_modules|__pycache__|build|coverage|\.cache|\.pytest_cache)(\/|$)/i.test(file)) return false;
  if (/(credential|token|secret|\.log$|\.pyc$|\.pem$|\.key$|\.archive|\.sqlite|\.sql$)/i.test(path.basename(file))) return false;
  if (file.startsWith('backend/')) return /\.(py|json|txt|sh)$/.test(file) || /^backend\/(Dockerfile[^/]*|\.dockerignore)$/.test(file);
  return /\.(jsx?|tsx?|json|css|html|svg|png|jpe?g|webp|ico|txt|md|ya?ml|lock|conf)$/.test(file) || /^frontend\/(Dockerfile[^/]*|\.dockerignore|\.browserslistrc|\.npmrc)$/.test(file);
});
const digest = buffer => crypto.createHash('sha256').update(buffer).digest('hex');
const manifest = { createdAt: new Date().toISOString(), branch: git('branch', '--show-current').trim(), head: git('rev-parse', 'HEAD').trim(), files: [] };
for (const file of files) {
  const source = path.join(root, file);
  if ((await fs.lstat(source)).isSymbolicLink()) throw new Error('Unexpected source symlink: ' + file);
  const content = await fs.readFile(source);
  const destination = path.join(target, file);
  await fs.mkdir(path.dirname(destination), { recursive: true });
  await fs.writeFile(destination, content, { flag: 'wx' });
  manifest.files.push({ path: file, bytes: content.length, sha256: digest(content) });
}
for (const file of manifest.files) {
  if (digest(await fs.readFile(path.join(root, file.path))) !== file.sha256) throw new Error('Source changed during snapshot: ' + file.path);
}
manifest.snapshotSha256 = digest(JSON.stringify(manifest.files));
await fs.writeFile(path.join(target, 'source-manifest.json'), JSON.stringify(manifest, null, 2) + '\n', { flag: 'wx' });
console.log(JSON.stringify({ target, files: files.length, sha256: manifest.snapshotSha256, head: manifest.head }));
