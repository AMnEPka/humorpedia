import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useNavigate } from 'react-router-dom';
import SeasonDetailPage from './SeasonDetailPage';
import publicApi from '../utils/api';
import { useHtmlPilotNavigation } from '../utils/htmlPilot';

jest.mock('../utils/api', () => ({ __esModule: true, default: {
  getKvnByPath: jest.fn(), getKvnChildren: jest.fn(), getKvnSeasonsNav: jest.fn(),
} }));
jest.mock('../utils/teamStorage', () => ({ teamStorage: {
  getTeams: jest.fn(() => ({})), updateFromSeason: jest.fn(),
} }));
jest.mock('../design-p4/SeasonPilot', () => ({ __esModule: true, default: ({ season, previous, next, seasonsNav }) => <>
  <h1>{season.title}</h1>
  <nav aria-label="Соседние сезоны">
    {previous && <a href={previous.to}>{previous.year}</a>}
    {next && <a href={next.to}>{next.year}</a>}
  </nav>
  {seasonsNav}
</> }));

const path = '/kvn/vul/vul-2021';
const items = [
  { id: 'first', slug: 'vul-2014', full_path: 'kvn/vul/vul-2014', year: 2014 },
  { id: 'current', slug: 'vul-2021', full_path: 'kvn/vul/vul-2021', year: 2021 },
  { id: 'last', slug: 'vul-2026', full_path: 'kvn/vul/vul-2026', year: 2026 },
];
const season = (year = 2021) => ({ title: 'Сезон ' + year, slug: 'vul-' + year, full_path: 'kvn/vul/vul-' + year,
  season_data: { year, league_slug: 'vul', stages: [] } });
const deferred = () => { let resolve, reject; const promise = new Promise((res, rej) => { resolve = res; reject = rej; }); return { promise, resolve, reject }; };
let root, navigate;
const originalFetch = global.fetch;
function Harness() {
  navigate = useNavigate();
  useHtmlPilotNavigation();
  return <SeasonDetailPage />;
}
async function mount() {
  await act(async () => root.render(<MemoryRouter initialEntries={[path]}><Harness /></MemoryRouter>));
}
async function flushMetadata() {
  await act(async () => { jest.runOnlyPendingTimers(); });
}
beforeEach(() => {
  jest.useFakeTimers();
  window.__PUBLIC_HTML_ENABLED__ = true;
  window.history.replaceState({}, '', path);
  document.head.innerHTML = '<title>Серверный сезон SEO</title><link rel="canonical" href="https://humorpedia.ru/kvn/vul/vul-2021">';
  document.body.innerHTML = '<section id="html-pilot-fallback" data-path="' + path + '">Исходный сезон</section><div id="root" hidden></div>';
  root = createRoot(document.getElementById('root'));
  publicApi.getKvnChildren.mockResolvedValue({ data: { items: [] } });
  publicApi.getKvnSeasonsNav.mockResolvedValue({ data: { items } });
  global.fetch = jest.fn().mockImplementation(async () => ({ ok: true, status: 200,
    json: async () => ({ status: 'ready', metadata: { title: 'SPA SEO', canonical_url: 'https://humorpedia.ru/kvn/vul/vul-2026' } }),
  }));
  jest.spyOn(console, 'error').mockImplementation(() => {});
});
afterEach(async () => {
  await act(async () => root.unmount());
  jest.useRealTimers();
  jest.restoreAllMocks();
  global.fetch = originalFetch;
  delete window.__PUBLIC_HTML_ENABLED__;
});

test('navigation uses compact years and finds actual neighbours across missing seasons', async () => {
  publicApi.getKvnByPath.mockResolvedValue({ data: season() });
  await mount();
  expect(publicApi.getKvnSeasonsNav).toHaveBeenCalledWith('vul');
  expect(publicApi.getKvnChildren).not.toHaveBeenCalled();
  const neighbours = document.querySelector('nav[aria-label="Соседние сезоны"]');
  expect(Array.from(neighbours.querySelectorAll('a')).map(link => link.getAttribute('href')))
    .toEqual(['/kvn/vul/vul-2014', '/kvn/vul/vul-2026']);
  expect(document.body.textContent).toContain('Все сезоны Высшей украинской лиги КВН');
  expect(Array.from(document.querySelectorAll('section a')).map(link => link.textContent)).toEqual(['2014', '2021', '2026']);
});

test('successful direct read reuses only the matching native head and SPA still fetches metadata', async () => {
  const request = deferred();
  publicApi.getKvnByPath.mockReturnValueOnce(request.promise).mockResolvedValue({ data: season(2026) });
  await mount();
  expect(document.getElementById('root').hidden).toBe(true);
  expect(document.title).toBe('Серверный сезон SEO');
  await act(async () => request.resolve({ data: season() }));
  await flushMetadata();
  expect(global.fetch).not.toHaveBeenCalled();
  expect(document.getElementById('html-pilot-fallback')).toBeNull();
  expect(document.getElementById('root').hidden).toBe(false);
  expect(document.title).toBe('Серверный сезон SEO');
  expect(document.querySelector('link[rel="canonical"]').href).toBe('https://humorpedia.ru' + path);
  await act(async () => navigate('/kvn/vul/vul-2026'));
  await flushMetadata();
  expect(global.fetch).toHaveBeenCalledTimes(1);
  expect(global.fetch.mock.calls[0][0]).toContain('path=%2Fkvn%2Fvul%2Fvul-2026');
  expect(document.title).toBe('SPA SEO');
  expect(document.querySelector('link[rel="canonical"]').href).toBe('https://humorpedia.ru/kvn/vul/vul-2026');
});

test('a fallback for another URL cannot skip the metadata read', async () => {
  document.getElementById('html-pilot-fallback').dataset.path = '/kvn/vul/vul-2014';
  publicApi.getKvnByPath.mockResolvedValue({ data: season() });
  await mount();
  await flushMetadata();
  expect(global.fetch).toHaveBeenCalledTimes(1);
  expect(document.title).toBe('SPA SEO');
});

test('network error still fetches metadata and preserves matching native content and canonical', async () => {
  publicApi.getKvnByPath.mockRejectedValue(new Error('Network unavailable'));
  global.fetch.mockRejectedValue(new Error('Metadata unavailable'));
  await mount();
  await flushMetadata();
  expect(global.fetch).toHaveBeenCalledTimes(1);
  expect(document.getElementById('html-pilot-fallback')).not.toBeNull();
  expect(document.getElementById('root').hidden).toBe(true);
  expect(document.querySelector('[role="status"]')).not.toBeNull();
  expect(document.querySelector('link[rel="canonical"]').href).toBe('https://humorpedia.ru' + path);
});
