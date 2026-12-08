import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import { renderRuntimeConfig } from './runtime-config.mjs';
import { writeGatewayBundle } from './public-html-gateway.mjs';

test('production config preserves native prefix and embeds the one analytics source', async () => {
  const config = await renderRuntimeConfig({publicHtmlEnabled: true, backendSameOrigin: true});
  assert.ok(config.startsWith('window.__PUBLIC_HTML_ENABLED__ = true;\nwindow.__BACKEND_URL__ = window.location.origin;\n'));
  const source = await readFile(new URL('../runtime/public-analytics.js', import.meta.url), 'utf8');
  assert.equal(config.split(source).length, 2);
  assert.doesNotThrow(() => new Function(config));
});

test('ordinary production build preserves the existing backend fallback', async () => {
  const config = await renderRuntimeConfig();
  const original = await readFile(new URL('../public/config.js', import.meta.url), 'utf8');
  assert.ok(config.startsWith(original));
  assert.ok(config.includes('70497451'));
  assert.ok(config.includes('G-VCSFT4KGPQ'));
});

test('gateway image modes reuse the same generated analytics payload', async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'humorpedia-analytics-'));
  try {
    const build = path.join(dir, 'build');
    const bundle = path.join(dir, 'bundle');
    await mkdir(build);
    await writeFile(path.join(build, 'public-html-release.json'), JSON.stringify({release_id: 'a'.repeat(64)}));
    await writeFile(path.join(build, 'index.html'), '<div id="root"></div>');
    await writeGatewayBundle(build, bundle, {backendOrigin: 'http://backend:8001'});
    for (const mode of ['disabled', 'enabled_noindex', 'enabled_index']) {
      const actual = await readFile(path.join(bundle, 'gateway-configs', mode + '.js'), 'utf8');
      assert.equal(actual, await renderRuntimeConfig({publicHtmlEnabled: mode !== 'disabled', backendSameOrigin: true}));
    }
    const entrypoint = await readFile(new URL('../docker/public-html-mode.sh', import.meta.url), 'utf8');
    assert.ok(entrypoint.includes('gateway-configs/$mode.js'));
  } finally { await rm(dir, {recursive: true, force: true}); }
});
