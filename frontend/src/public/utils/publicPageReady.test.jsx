import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import { usePublicPageReady } from './htmlPilot';

let root;
const metadata = {title:'News SEO', description:'Public description', canonical_url:'https://humorpedia.ru/news/one?page=2', robots:'noindex,follow', og_type:'article', image_url:'https://humorpedia.ru/share.png', image_alt:'News', locale:'ru_RU', lang:'ru'};
const originalFetch = global.fetch;
function Harness(props) { usePublicPageReady(props); return <p>Actual page</p>; }
function render(props) { act(() => root.render(<MemoryRouter initialEntries={['/news/one?page=2']}><Harness {...props} /></MemoryRouter>)); }
async function flush() { await act(async () => { jest.runOnlyPendingTimers(); await Promise.resolve(); await Promise.resolve(); }); }

beforeEach(() => {
  jest.useFakeTimers();
  global.IS_REACT_ACT_ENVIRONMENT = true;
  window.__PUBLIC_HTML_ENABLED__ = true;
  document.head.innerHTML = '<title>Server SEO</title><link rel="canonical" href="https://humorpedia.ru/news/one?page=2">';
  document.body.innerHTML = '<div id="html-pilot-fallback" data-path="/news/one?page=2">Complete server text</div><div id="root" hidden></div>';
  root = createRoot(document.getElementById('root'));
  global.fetch = jest.fn().mockResolvedValue({ok:true, status:200, json:async () => ({status:'ready', metadata})});
});
afterEach(async () => { await act(async () => root.unmount()); jest.useRealTimers(); delete window.__PUBLIC_HTML_ENABLED__; global.fetch = originalFetch; });

test('keeps complete server fallback until actual route finishes, then commits query metadata', async () => {
  render({loading:true}); await flush();
  expect(fetch).not.toHaveBeenCalled();
  expect(document.getElementById('html-pilot-fallback')).not.toBeNull();
  render({loading:false}); await flush();
  expect(fetch.mock.calls[0][0]).toContain('path=%2Fnews%2Fone%3Fpage%3D2');
  expect(fetch.mock.calls[0][1].credentials).toBe('omit');
  expect(document.getElementById('html-pilot-fallback')).toBeNull();
  expect(document.getElementById('root').dataset.htmlPilotReady).toBe('/news/one?page=2');
  expect(document.title).toBe('News SEO');
});

test.each(['metadata-network', 'actual-page-network'])('%s keeps fallback and server head', async kind => {
  if (kind === 'metadata-network') fetch.mockRejectedValue(new Error('offline'));
  render({loading:false, error:kind === 'actual-page-network' ? 'failed actual read' : null}); await flush();
  expect(document.getElementById('html-pilot-fallback')).not.toBeNull();
  expect(document.title).toBe('Server SEO');
  expect(document.getElementById('root').hidden).toBe(true);
  expect(document.querySelector('[role="status"]').textContent).toContain('Не удалось');
});

test('confirmed missing route removes fallback and clears canonical without masking it as ready', async () => {
  fetch.mockResolvedValue({ok:false, status:404});
  render({loading:false, error:'missing'}); await flush();
  expect(document.getElementById('html-pilot-fallback')).toBeNull();
  expect(document.querySelector('link[rel="canonical"]')).toBeNull();
  expect(document.querySelector('meta[name="robots"]').content).toBe('noindex,follow');
});

test('disabled public HTML does not make metadata requests', async () => {
  window.__PUBLIC_HTML_ENABLED__ = false;
  render({loading:false}); await flush();
  expect(fetch).not.toHaveBeenCalled();
});

test('waits for content from the current pathname before starting query metadata', async () => {
  render({contentPath: 'news/previous'}); await flush();
  expect(fetch).not.toHaveBeenCalled();
  expect(document.getElementById('html-pilot-fallback')).not.toBeNull();
  render({contentPath: '/news/one/'}); await flush();
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(document.title).toBe('News SEO');
  expect(document.querySelector('link[rel="canonical"]').href).toBe('https://humorpedia.ru/news/one?page=2');
});

test('a failed content read can still confirm missing metadata without a loaded content path', async () => {
  fetch.mockResolvedValue({ok:false, status:404});
  render({contentPath:null, error:'missing'}); await flush();
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(document.querySelector('meta[name="robots"]').content).toBe('noindex,follow');
  expect(document.querySelector('link[rel="canonical"]')).toBeNull();
});
