import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useNavigate } from 'react-router-dom';
import SeasonDetailPage from './SeasonDetailPage';
import SectionDetailPage from './SectionDetailPage';
import publicApi from '../utils/api';
import { useHtmlPilotNavigation } from '../utils/htmlPilot';

jest.mock('../utils/api', () => ({ __esModule: true, default: {
  getKvnByPath: jest.fn(), getKvnChildren: jest.fn(), getKvnSeasonsNav: jest.fn(),
  getSectionByPath: jest.fn(), lookupRedirect: jest.fn(),
} }));
jest.mock('../utils/teamStorage', () => ({ teamStorage: {
  getTeams: jest.fn(() => ({})), updateFromSeason: jest.fn(),
} }));
jest.mock('../components/ModuleRenderer', () => ({ __esModule: true, default: () => null, ModuleList: () => null }));
jest.mock('../components/RelatedArticles', () => () => null);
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
function Harness({ useSection = false }) {
  navigate = useNavigate();
  useHtmlPilotNavigation();
  return useSection ? <SectionDetailPage /> : <SeasonDetailPage />;
}
async function mount(useSection = false) {
  await act(async () => root.render(<MemoryRouter initialEntries={[path]}><Harness useSection={useSection} /></MemoryRouter>));
}
const neighbourLinks = () => Array.from(document.querySelectorAll('nav[aria-label="Соседние сезоны"] a'))
  .map(link => link.getAttribute('href'));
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
  expect(publicApi.getKvnSeasonsNav).toHaveBeenCalledTimes(1);
  expect(publicApi.getKvnChildren).not.toHaveBeenCalled();
  const neighbours = document.querySelector('nav[aria-label="Соседние сезоны"]');
  expect(Array.from(neighbours.querySelectorAll('a')).map(link => link.getAttribute('href')))
    .toEqual(['/kvn/vul/vul-2014', '/kvn/vul/vul-2026']);
  expect(document.body.textContent).toContain('Все сезоны Высшей украинской лиги КВН');
  expect(Array.from(document.querySelectorAll('section a')).map(link => link.textContent)).toEqual(['2014', '2021', '2026']);
});

test('changing the season in place reuses league navigation and selects neighbours from the new URL', async () => {
  const nextSeason = deferred();
  publicApi.getKvnByPath.mockResolvedValueOnce({ data: season() }).mockReturnValueOnce(nextSeason.promise);
  await mount();
  await act(async () => navigate('/kvn/vul/vul-2026'));
  await act(async () => nextSeason.resolve({ data: season(2026) }));
  expect(neighbourLinks()).toEqual(['/kvn/vul/vul-2021']);
  expect(publicApi.getKvnSeasonsNav).toHaveBeenCalledTimes(1);
});

test('the real section route keeps one navigation read through season unmounts and back navigation', async () => {
  const nextSeason = deferred();
  publicApi.getKvnByPath.mockResolvedValueOnce({ data: season() })
    .mockReturnValueOnce(nextSeason.promise).mockResolvedValueOnce({ data: season() });
  await mount(true);
  expect(publicApi.getKvnSeasonsNav).toHaveBeenCalledTimes(1);
  await act(async () => navigate('/kvn/vul/vul-2026'));
  expect(document.querySelector('h1')).toBeNull();
  await act(async () => nextSeason.resolve({ data: season(2026) }));
  expect(neighbourLinks()).toEqual(['/kvn/vul/vul-2021']);
  expect(publicApi.getKvnSeasonsNav).toHaveBeenCalledTimes(1);
  await act(async () => navigate(-1));
  expect(neighbourLinks()).toEqual(['/kvn/vul/vul-2014', '/kvn/vul/vul-2026']);
  expect(publicApi.getKvnSeasonsNav).toHaveBeenCalledTimes(1);
});

test('the real section route reuses a pending navigation read after remount', async () => {
  const navigation = deferred();
  publicApi.getKvnByPath.mockResolvedValueOnce({ data: season() }).mockResolvedValueOnce({ data: season(2026) });
  publicApi.getKvnSeasonsNav.mockReturnValueOnce(navigation.promise);
  await mount(true);
  await act(async () => navigate('/kvn/vul/vul-2026'));
  await act(async () => navigation.resolve({ data: { items } }));
  expect(neighbourLinks()).toEqual(['/kvn/vul/vul-2021']);
  expect(publicApi.getKvnSeasonsNav).toHaveBeenCalledTimes(1);
});

test.each(['success', 'error'])('a late %s from the previous league cannot replace or evict the current navigation', async (outcome) => {
  const oldNavigation = deferred();
  const otherItems = [
    { id: 'ml-first', slug: 'ml-2015', full_path: 'kvn/ml-kvn/ml-2015', year: 2015 },
    { id: 'ml-current', slug: 'ml-2019', full_path: 'kvn/ml-kvn/ml-2019', year: 2019 },
    { id: 'ml-last', slug: 'ml-2024', full_path: 'kvn/ml-kvn/ml-2024', year: 2024 },
  ];
  const otherSeason = year => ({ title: 'Международная ' + year, slug: 'ml-' + year,
    full_path: 'kvn/ml-kvn/ml-' + year, season_data: { year, league_slug: 'ml-kvn', stages: [] } });
  publicApi.getKvnByPath.mockResolvedValueOnce({ data: season() })
    .mockResolvedValueOnce({ data: otherSeason(2019) }).mockResolvedValueOnce({ data: otherSeason(2024) });
  publicApi.getKvnSeasonsNav.mockReturnValueOnce(oldNavigation.promise).mockResolvedValue({ data: { items: otherItems } });
  await mount(true);
  await act(async () => navigate('/kvn/ml-kvn/ml-2019'));
  expect(neighbourLinks()).toEqual(['/kvn/ml-kvn/ml-2015', '/kvn/ml-kvn/ml-2024']);
  await act(async () => outcome === 'success'
    ? oldNavigation.resolve({ data: { items } }) : oldNavigation.reject(new Error('Old league unavailable')));
  expect(neighbourLinks()).toEqual(['/kvn/ml-kvn/ml-2015', '/kvn/ml-kvn/ml-2024']);
  expect(document.querySelector('section').textContent).not.toContain('2021');
  await act(async () => navigate('/kvn/ml-kvn/ml-2024'));
  expect(neighbourLinks()).toEqual(['/kvn/ml-kvn/ml-2019']);
  expect(publicApi.getKvnSeasonsNav.mock.calls).toEqual([['vul'], ['ml-kvn']]);
});

test.each(['/kvn/vul', '/kvn/vul/history', '/kvn/vul/missing'])('leaving seasons for %s discards navigation so returning reads updated visibility', async (destination) => {
  publicApi.getKvnByPath.mockResolvedValueOnce({ data: season() });
  if (destination.endsWith('/missing')) {
    publicApi.getKvnByPath.mockRejectedValueOnce(new Error('Not found'));
    publicApi.getSectionByPath.mockRejectedValueOnce(new Error('Not found'));
    publicApi.lookupRedirect.mockResolvedValueOnce({ data: { found: false } });
  } else {
    publicApi.getKvnByPath.mockResolvedValueOnce({ data: { title: 'Раздел лиги', slug: 'vul', full_path: destination.slice(1),
      page_format: 'modules', modules: [], children: [] } });
  }
  publicApi.getKvnByPath.mockResolvedValueOnce({ data: season() });
  publicApi.getKvnSeasonsNav.mockResolvedValueOnce({ data: { items } })
    .mockResolvedValueOnce({ data: { items: items.slice(1) } });
  await mount(true);
  expect(neighbourLinks()).toEqual(['/kvn/vul/vul-2014', '/kvn/vul/vul-2026']);
  await act(async () => navigate(destination));
  await act(async () => navigate(path));
  expect(neighbourLinks()).toEqual(['/kvn/vul/vul-2026']);
  expect(document.querySelector('section').textContent).not.toContain('2014');
  expect(publicApi.getKvnSeasonsNav.mock.calls).toEqual([['vul'], ['vul']]);
});

test.each(['success', 'error'])('a late section %s after leaving cannot evict a newer season navigation', async (outcome) => {
  const oldSection = deferred();
  publicApi.getKvnByPath.mockResolvedValueOnce({ data: season() }).mockReturnValueOnce(oldSection.promise)
    .mockResolvedValueOnce({ data: season(2026) }).mockResolvedValueOnce({ data: season() });
  await mount(true);
  await act(async () => navigate('/kvn/vul/history'));
  await act(async () => navigate('/kvn/vul/vul-2026'));
  await act(async () => outcome === 'success'
    ? oldSection.resolve({ data: { title: 'История лиги', page_format: 'modules' } })
    : oldSection.reject(new Error('Old section unavailable')));
  expect(neighbourLinks()).toEqual(['/kvn/vul/vul-2021']);
  await act(async () => navigate(path));
  expect(neighbourLinks()).toEqual(['/kvn/vul/vul-2014', '/kvn/vul/vul-2026']);
  expect(publicApi.getKvnSeasonsNav).toHaveBeenCalledTimes(1);
  expect(publicApi.getSectionByPath).not.toHaveBeenCalled();
});

test('a failed navigation read keeps legacy links and allows a read on the next season mount', async () => {
  const fallbackSeason = season();
  fallbackSeason.season_data.prev_season = 'vul-2014';
  fallbackSeason.season_data.next_season = 'vul-2026';
  publicApi.getKvnByPath.mockResolvedValueOnce({ data: fallbackSeason }).mockResolvedValueOnce({ data: season(2026) });
  publicApi.getKvnSeasonsNav.mockRejectedValueOnce(new Error('Navigation unavailable'))
    .mockResolvedValueOnce({ data: { items } });
  await mount(true);
  expect(neighbourLinks()).toEqual(['/kvn/vul/vul-2014', '/kvn/vul/vul-2026']);
  expect(document.body.textContent).not.toContain('Все сезоны');
  await act(async () => navigate('/kvn/vul/vul-2026'));
  expect(neighbourLinks()).toEqual(['/kvn/vul/vul-2021']);
  expect(publicApi.getKvnSeasonsNav).toHaveBeenCalledTimes(2);
});

test('navigation can find the current season by full_path when its compact row has no slug', async () => {
  publicApi.getKvnByPath.mockResolvedValue({ data: season() });
  publicApi.getKvnSeasonsNav.mockResolvedValue({ data: { items: [items[0], { ...items[1], slug: undefined, full_path: '/' + items[1].full_path }, items[2]] } });
  await mount();
  expect(neighbourLinks()).toEqual(['/kvn/vul/vul-2014', '/kvn/vul/vul-2026']);
  expect(publicApi.getKvnSeasonsNav).toHaveBeenCalledTimes(1);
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
