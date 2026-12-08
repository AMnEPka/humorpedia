import React, { act, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useNavigate } from 'react-router-dom';
import SeasonDetailPage from './SeasonDetailPage';
import { useHtmlPilotNavigation } from '../utils/htmlPilot';
import publicApi from '../utils/api';

jest.mock('../utils/api', () => ({ __esModule: true, default: { getKvnSeasonsNav: jest.fn() } }));
jest.mock('../utils/teamStorage', () => ({ teamStorage: {
  getTeams: jest.fn(() => ({})), updateFromSeason: jest.fn(),
} }));
jest.mock('../design-p4/SeasonPilot', () => ({ __esModule: true, default: ({ season }) => <h1>{season.title}</h1> }));

const path2009 = '/kvn/vl-kvn/vl-2009';
const path2010 = '/kvn/vl-kvn/vl-2010';
const season = year => ({ title: `Сезон ${year}`, slug: `vl-${year}`, full_path: `kvn/vl-kvn/vl-${year}`,
  season_data: { year, league_slug: 'vl-kvn', stages: [] } });
let root, navigate, setData;
const originalFetch = global.fetch;

function Harness({ initialData }) {
  const [data, updateData] = useState(initialData);
  setData = updateData;
  navigate = useNavigate();
  useHtmlPilotNavigation();
  return <SeasonDetailPage seasonData={data} />;
}

async function flushMetadata() {
  await act(async () => { jest.runOnlyPendingTimers(); });
}

beforeEach(() => {
  jest.useFakeTimers();
  window.__PUBLIC_HTML_ENABLED__ = true;
  window.history.replaceState({}, '', path2009);
  document.head.innerHTML = `<title>Сезон 2009 SEO</title><link rel="canonical" href="https://humorpedia.ru${path2009}">`;
  document.body.innerHTML = `<section id="html-pilot-fallback" data-path="${path2009}">Серверный сезон</section><div id="root" hidden></div>`;
  root = createRoot(document.getElementById('root'));
  publicApi.getKvnSeasonsNav.mockResolvedValue({ data: { items: [] } });
  global.fetch = jest.fn(async url => {
    const path = new URL(url).searchParams.get('path');
    const year = path === path2009 ? 2009 : 2010;
    return { ok:true, status:200, json:async () => ({ status:'ready', metadata: {
      title:`Сезон ${year} SEO`, canonical_url:`https://humorpedia.ru${path}`,
    } }) };
  });
});

afterEach(async () => {
  await act(async () => root.unmount());
  jest.useRealTimers();
  global.fetch = originalFetch;
  delete window.__PUBLIC_HTML_ENABLED__;
});

test.each([['link', true], ['back', true], ['link', false], ['back', false]])(
  'starts one current metadata request after season content arrives via %s navigation with full_path=%s', async (returnMode, withPath) => {
  const loadedSeason = year => ({ ...season(year), full_path: withPath ? `kvn/vl-kvn/vl-${year}` : undefined });
  await act(async () => root.render(<MemoryRouter initialEntries={[path2009]}><Harness initialData={loadedSeason(2009)} /></MemoryRouter>));
  await flushMetadata();
  expect(fetch).not.toHaveBeenCalled();
  expect(document.getElementById('html-pilot-fallback')).toBeNull();
  expect(document.getElementById('root').hidden).toBe(false);
  expect(document.title).toBe('Сезон 2009 SEO');
  expect(document.querySelector('h1').textContent).toBe('Сезон 2009');

  // При новом URL родитель ещё может передавать сезон предыдущего экрана.
  await act(async () => navigate(path2010));
  await flushMetadata();
  expect(fetch).not.toHaveBeenCalled();
  await act(async () => setData(loadedSeason(2010)));
  await flushMetadata();
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch.mock.calls[0][1].signal.aborted).toBe(false);
  expect(document.title).toBe('Сезон 2010 SEO');
  expect(document.querySelector('h1').textContent).toBe('Сезон 2010');
  expect(document.querySelector('link[rel="canonical"]').href).toBe('https://humorpedia.ru/kvn/vl-kvn/vl-2010');

  await act(async () => navigate(returnMode === 'back' ? -1 : path2009));
  await flushMetadata();
  expect(fetch).toHaveBeenCalledTimes(1);
  await act(async () => setData(loadedSeason(2009)));
  await flushMetadata();
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(fetch.mock.calls[1][1].signal.aborted).toBe(false);
  expect(document.title).toBe('Сезон 2009 SEO');
  expect(document.querySelector('h1').textContent).toBe('Сезон 2009');
  expect(document.querySelector('link[rel="canonical"]').href).toBe('https://humorpedia.ru/kvn/vl-kvn/vl-2009');
});
