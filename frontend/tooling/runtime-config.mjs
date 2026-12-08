import { readFile } from 'node:fs/promises';

/** Один payload для обычной сборки, gateway image и замены production bind mount. */
export async function renderRuntimeConfig({publicHtmlEnabled, backendSameOrigin = false} = {}) {
  if (publicHtmlEnabled !== undefined && typeof publicHtmlEnabled !== 'boolean') throw new Error('Invalid public HTML flag');
  if (typeof backendSameOrigin !== 'boolean') throw new Error('Invalid backend flag');
  let config = '';
  if (publicHtmlEnabled !== undefined) config += 'window.__PUBLIC_HTML_ENABLED__ = ' + publicHtmlEnabled + ';\n';
  if (backendSameOrigin) config += 'window.__BACKEND_URL__ = window.location.origin;\n';
  else config += await readFile(new URL('../public/config.js', import.meta.url), 'utf8');
  return config + '\n' + await readFile(new URL('../runtime/public-analytics.js', import.meta.url), 'utf8');
}
