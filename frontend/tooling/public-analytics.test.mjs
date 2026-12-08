import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { JSDOM, VirtualConsole } from 'jsdom';

const source = await readFile(new URL('../runtime/public-analytics.js', import.meta.url), 'utf8');
const flush = () => new Promise(resolve => setTimeout(resolve, 0));
function browser(url = 'https://humorpedia.ru/people/one', {fallback = false, canonical = true, referrer = '', virtualConsole} = {}) {
  const parsed = new URL(url);
  const dom = new JSDOM('<!doctype html><html><head><title>Люди | humorpedia.ru</title>'
    + (canonical ? '<link rel="canonical" href="' + parsed.origin + parsed.pathname + '">' : '')
    + '</head><body><div id="root"></div>'
    + (fallback ? '<main id="html-pilot-fallback" data-path="' + parsed.pathname + parsed.search.replaceAll('&', '&amp;') + '">Страница</main>' : '')
    + '</body></html>', {url, runScripts: 'outside-only', ...(referrer ? {referrer} : {}), ...(virtualConsole ? {virtualConsole} : {})});
  dom.window.__PUBLIC_HTML_ENABLED__ = true;
  return dom;
}
const metrica = dom => Array.from(dom.window.ym?.a || [], args => Array.from(args));
const google = dom => Array.from(dom.window.dataLayer || [], args => Array.from(args));
const hits = dom => metrica(dom).filter(args => args[1] === 'hit');
const views = dom => google(dom).filter(args => args[0] === 'event' && args[1] === 'page_view');
async function ready(dom, target = dom.window.location.pathname + dom.window.location.search, {canonical = true, navigate = true} = {}) {
  const {window} = dom;
  if (navigate) window.history.pushState({}, '', target);
  const root = window.document.getElementById('root');
  root.removeAttribute('data-html-pilot-ready');
  window.document.getElementById('html-pilot-fallback')?.remove();
  window.document.querySelector('link[rel="canonical"]')?.remove();
  if (canonical) {
    const link = window.document.createElement('link');
    link.rel = 'canonical'; link.href = window.location.href;
    window.document.head.appendChild(link);
  }
  root.setAttribute('data-html-pilot-ready', window.location.pathname + window.location.search);
  await flush();
}
function paintedApp(dom) {
  const root = dom.window.document.getElementById('root');
  root.innerHTML = '<main id="hp-p4-main" class="public-content"><section><h1>Первый маршрут</h1><p>Публичный текст</p></section></main>';
  let frames = [];
  dom.window.requestAnimationFrame = callback => { frames.push(callback); return frames.length; };
  const main = root.firstElementChild;
  main.getClientRects = () => root.hidden ? [] : [{}];
  return {
    root, main,
    async paint() {
      const current = frames; frames = [];
      current.forEach(callback => callback(0));
      await flush();
    },
    async transition(target, html) {
      dom.window.history.pushState({}, '', target);
      root.removeAttribute('data-html-pilot-ready');
      dom.window.document.querySelector('link[rel="canonical"]')?.remove();
      if (html !== undefined) main.innerHTML = html;
      await flush();
    },
  };
}

test('SPA content painted before metadata counts a new route and Back once, without stale headings or late duplicates', async () => {
  const dom = browser();
  try {
    const app = paintedApp(dom);
    dom.window.eval(source);
    await ready(dom);
    assert.equal(hits(dom).length, 1);
    await app.transition('/news/new');
    await app.paint(); await app.paint();
    assert.equal(hits(dom).length, 1, 'previous route DOM must not count for the new address');
    app.main.innerHTML = '<section><h1>Новая новость</h1><p>Впервые загруженный текст</p></section>';
    await flush();
    await app.paint();
    assert.equal(hits(dom).length, 1, 'wait for the first paint');
    await app.paint();
    assert.equal(hits(dom).length, 2);
    assert.equal(hits(dom)[1][2], 'https://humorpedia.ru/news/new');
    assert.equal(hits(dom)[1][3].title, 'Новая новость | humorpedia.ru');
    await ready(dom, undefined, {navigate: false});
    assert.equal(hits(dom).length, 2, 'late metadata marker must not duplicate the view');
    await new Promise(resolve => {
      dom.window.addEventListener('popstate', resolve, {once: true});
      dom.window.history.back();
    });
    await app.paint(); await app.paint();
    assert.equal(hits(dom).length, 2, 'Back must not count the previous route heading');
    app.main.innerHTML = '<section><h1>Первый маршрут</h1><p>Видимый текст после Back</p></section>';
    dom.window.document.querySelector('link[rel="canonical"]')?.remove();
    await flush();
    await app.paint(); await app.paint();
    assert.equal(hits(dom).length, 3);
    assert.equal(hits(dom)[2][2], 'https://humorpedia.ru/people/one');
    await ready(dom, undefined, {navigate: false});
    assert.equal(hits(dom).length, 3);
  } finally { dom.window.close(); }
});

test('SPA fallback waits for visible content and rejects loading, errors, not_found and preview', async () => {
  const dom = browser();
  try {
    const app = paintedApp(dom);
    dom.window.eval(source);
    await ready(dom);
    for (const [target, html, hidden] of [
      ['/news/pending', '<div><svg class="animate-spin"></svg></div>', false],
      ['/news/hidden', '<section><h1>Невидимая новость</h1></section>', true],
      ['/news/error', '<section><h1>Ошибка загрузки</h1><p role="alert">Ошибка</p></section>', false],
      ['/missing', '<section><h1>Страница не найдена</h1></section>', false],
      ['/preview/news', '<section><h1>Предпросмотр</h1></section>', false],
    ]) {
      app.root.hidden = hidden;
      await app.transition(target, html);
      await app.paint(); await app.paint();
      assert.equal(hits(dom).length, 1, target);
    }
  } finally { dom.window.close(); }
});

test('mutations on an already counted page do not repeatedly measure layout', async () => {
  const dom = browser();
  try {
    const app = paintedApp(dom);
    let measurements = 0;
    app.main.getClientRects = () => { measurements++; return [{}]; };
    dom.window.eval(source);
    await ready(dom);
    const measured = measurements;
    app.main.appendChild(dom.window.document.createElement('p'));
    await flush();
    app.main.appendChild(dom.window.document.createElement('p'));
    await flush();
    assert.equal(measurements, measured);
    assert.equal(hits(dom).length, 1);
  } finally { dom.window.close(); }
});

test('waits for real public readiness and initializes both SDKs asynchronously once', async () => {
  const dom = browser();
  try {
    dom.window.eval(source);
    await flush();
    assert.equal(dom.window.document.querySelectorAll('script[src]').length, 0);
    await ready(dom);
    assert.equal(hits(dom).length, 1);
    assert.equal(views(dom).length, 0);
    assert.equal(metrica(dom)[0][0], 70497451);
    assert.equal(metrica(dom)[0][2].defer, true);
    assert.equal(metrica(dom)[0][2].trackHash, false);
    assert.equal(google(dom).find(args => args[0] === 'config')[1], 'G-VCSFT4KGPQ');
    assert.equal(google(dom).find(args => args[0] === 'config')[2].send_page_view, true);
    assert.equal(google(dom).find(args => args[0] === 'config')[2].page_location, undefined);
    assert.equal(google(dom).find(args => args[0] === 'config')[2].page_title, undefined);
    const scripts = Array.from(dom.window.document.querySelectorAll('script[src]'));
    assert.equal(scripts.length, 2);
    assert.ok(scripts.every(script => script.async && script.referrerPolicy === 'no-referrer'));
  } finally { dom.window.close(); }
});

test('visible native document is counted at DOMContentLoaded and hydration is deduplicated', async () => {
  const dom = browser('https://humorpedia.ru/people/one?utm_source=example', {fallback: true});
  try {
    dom.window.eval(source);
    await flush();
    assert.equal(hits(dom).length, 1);
    await ready(dom);
    dom.window.eval(source);
    await ready(dom);
    assert.equal(hits(dom).length, 1);
    assert.equal(google(dom).filter(args => args[0] === 'config').length, 1);
    assert.equal(views(dom).length, 0);
  } finally { dom.window.close(); }
});

test('SPA and query navigation count once; hash and repeated readiness do not', async () => {
  const dom = browser();
  try {
    const originalPush = dom.window.history.pushState;
    const originalReplace = dom.window.history.replaceState;
    dom.window.eval(source);
    await ready(dom);
    await ready(dom, '/people/two');
    await ready(dom, '/people/one');
    await ready(dom, '/people/one?page=2');
    await ready(dom, '/people/one?page=3');
    await ready(dom, '/people/one?page=3#biography');
    await ready(dom, '/people/one?page=3#facts');
    assert.equal(hits(dom).length, 5);
    assert.equal(google(dom).filter(args => args[0] === 'config').length, 1);
    assert.equal(views(dom).length, 0);
    assert.equal(dom.window.history.pushState, originalPush);
    assert.equal(dom.window.history.replaceState, originalReplace);
  } finally { dom.window.close(); }
});

test('actual browser back and forward count the restored public documents once', async () => {
  const dom = browser();
  try {
    dom.window.eval(source);
    await ready(dom);
    await ready(dom, '/people/two');
    async function restore(direction) {
      await new Promise(resolve => {
        dom.window.addEventListener('popstate', resolve, {once: true});
        dom.window.history[direction]();
      });
      await ready(dom, undefined, {navigate: false});
    }
    await restore('back');
    assert.equal(dom.window.location.pathname, '/people/one');
    await restore('forward');
    assert.equal(dom.window.location.pathname, '/people/two');
    assert.equal(hits(dom).length, 4);
    assert.equal(views(dom).length, 0);
  } finally { dom.window.close(); }
});

test('manual Metrica strips query/hash and search terms; Google uses only its automatic scheme', async () => {
  const dom = browser('https://humorpedia.ru/search?q=first-search#private', {
    fallback: true, referrer: 'https://humorpedia.ru/admin/comments?token=referrer-secret#private',
  });
  try {
    dom.window.document.title = 'Поиск: person@example.com | humorpedia.ru';
    dom.window.eval(source);
    await flush();
    await ready(dom, '/search?q=second-search');
    assert.equal(hits(dom).length, 2);
    assert.equal(views(dom).length, 0);
    assert.equal(hits(dom)[0][2], 'https://humorpedia.ru/search');
    assert.equal(google(dom).find(args => args[0] === 'config')[2].page_referrer, '');
    const payload = JSON.stringify([metrica(dom), google(dom)]);
    for (const secret of ['person@', 'example.com', 'first-search', 'second-search', 'secret', '#private', '?q=']) assert.ok(!payload.includes(secret), secret);
  } finally { dom.window.close(); }
});

test('safe public external referrer retains attribution without query or fragment', async () => {
  const dom = browser('https://humorpedia.ru/', {fallback: true, referrer: 'https://example.org/article?email=private#secret'});
  try {
    dom.window.eval(source);
    await flush();
    assert.equal(google(dom).find(args => args[0] === 'config')[2].page_referrer, 'https://example.org/article');
    assert.equal(hits(dom)[0][3].referer, 'https://example.org/article');
    await ready(dom, '/people');
    assert.equal(hits(dom)[1][3].referer, 'https://humorpedia.ru/');
  } finally { dom.window.close(); }
});

test('never loads trackers on development, stage, HTTP or noncanonical hosts', async () => {
  for (const origin of ['http://humorpedia.ru', 'https://www.humorpedia.ru', 'https://stage.humorpedia.ru', 'http://localhost:3000', 'https://humorpedia.ru:8443']) {
    const dom = browser(origin + '/people/one', {fallback: true});
    try {
      dom.window.eval(source);
      await ready(dom);
      assert.equal(dom.window.document.querySelectorAll('script[src]').length, 0, origin);
      assert.equal(hits(dom).length, 0, origin);
    } finally { dom.window.close(); }
  }
});

test('admin, preview and technical paths, including encoded aliases, never load trackers', async () => {
  for (const route of ['/admin', '/admin/login?token=secret', '/preview/person', '/%61dmin/login', '/%70review/x', '/api/x', '/_internal/public-html/state', '/health', '/config.js', '/sitemap.xml', '/images/x.jpg', '/manager/index.php']) {
    const dom = browser('https://humorpedia.ru' + route, {fallback: true});
    try {
      dom.window.eval(source);
      await ready(dom);
      assert.equal(hits(dom).length, 0, route);
      assert.equal(dom.window.document.querySelectorAll('script[src]').length, 0, route);
    } finally { dom.window.close(); }
  }
});

test('sensitive tokens and recognized PII in direct URL queries never load SDKs', async () => {
  for (const query of ['moderator_token=secret', 'access_token=secret', 'auth=secret', 'api_key=secret', 'email=private', 'phone=private', 'q=person%40example.com', 'q=eyJabc.defghi.signature']) {
    const dom = browser('https://humorpedia.ru/people/one?' + query, {fallback: true});
    try {
      dom.window.eval(source);
      await ready(dom);
      assert.equal(hits(dom).length, 0, query);
      assert.equal(dom.window.document.querySelectorAll('script[src]').length, 0, query);
      assert.equal(dom.window['ga-disable-G-VCSFT4KGPQ'], true);
    } finally { dom.window.close(); }
  }
});

test('excluded SPA states suppress SDK collection and do not produce manual hits', async () => {
  const dom = browser();
  try {
    dom.window.eval(source);
    await ready(dom);
    assert.equal(dom.window['ga-disable-G-VCSFT4KGPQ'], false);
    await ready(dom, '/admin/login?token=secret');
    assert.equal(hits(dom).length, 1);
    assert.equal(dom.window['ga-disable-G-VCSFT4KGPQ'], true);
    await ready(dom, '/people/one');
    assert.equal(hits(dom).length, 2);
    assert.equal(dom.window['ga-disable-G-VCSFT4KGPQ'], false);
    assert.equal(google(dom).filter(args => args[0] === 'config').length, 1);
  } finally { dom.window.close(); }
});

test('private internal links leave the document before React Link handles navigation', async () => {
  const errors = [];
  const virtualConsole = new VirtualConsole();
  virtualConsole.on('jsdomError', error => errors.push(error));
  const dom = browser(undefined, {virtualConsole});
  try {
    dom.window.eval(source);
    await ready(dom);
    let reactHandled = false;
    dom.window.document.addEventListener('click', () => { reactHandled = true; });
    const link = dom.window.document.createElement('a');
    link.href = '/admin/login?token=secret';
    dom.window.document.body.appendChild(link);
    const event = new dom.window.MouseEvent('click', {bubbles: true, cancelable: true, button: 0});
    link.dispatchEvent(event);
    assert.equal(event.defaultPrevented, true);
    assert.equal(reactHandled, false);
    assert.equal(errors.length, 1);
    assert.match(errors[0].message, /navigation/);
  } finally { dom.window.close(); }
});

test('direct admin and preview documents preserve their own SPA link handlers without SDKs', async () => {
  for (const entry of ['/admin', '/preview/person']) {
    const errors = [];
    const virtualConsole = new VirtualConsole();
    virtualConsole.on('jsdomError', error => errors.push(error));
    const dom = browser('https://humorpedia.ru' + entry, {virtualConsole});
    try {
      dom.window.eval(source);
      await flush();
      let reactHandled = false;
      let alreadyPrevented;
      dom.window.document.addEventListener('click', event => {
        reactHandled = true;
        alreadyPrevented = event.defaultPrevented;
        event.preventDefault();
      });
      const link = dom.window.document.createElement('a');
      link.href = '/admin/settings';
      dom.window.document.body.appendChild(link);
      link.dispatchEvent(new dom.window.MouseEvent('click', {bubbles: true, cancelable: true, button: 0}));
      assert.equal(reactHandled, true, entry);
      assert.equal(alreadyPrevented, false, entry);
      assert.equal(errors.length, 0, entry);
      assert.equal(dom.window.document.querySelectorAll('script[src]').length, 0, entry);
    } finally { dom.window.close(); }
  }
});

test('not-found and old aliases are not counted before the final canonical document', async () => {
  const dom = browser('https://humorpedia.ru/old-person.html', {fallback: true});
  try {
    dom.window.document.querySelector('link[rel="canonical"]').href = 'https://humorpedia.ru/people/one';
    dom.window.eval(source);
    await flush();
    assert.equal(hits(dom).length, 0);
    await ready(dom, '/people/one');
    assert.equal(hits(dom).length, 1);
    await ready(dom, '/missing', {canonical: false});
    assert.equal(hits(dom).length, 1);
    await ready(dom, '/people/one');
    assert.equal(hits(dom).length, 2);
  } finally { dom.window.close(); }
});
