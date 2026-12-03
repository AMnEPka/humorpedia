import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { Link, MemoryRouter, Route, Routes, useLocation, useNavigationType } from 'react-router-dom';
import TeamDetailPage from './TeamDetailPage';
import publicApi from '../utils/api';

jest.mock('../utils/api', () => {
  const api = Object.fromEntries([
    'getTeam', 'getTeamByPath', 'getRedirectLookup', 'getTeamMembers',
    'getTeamProjects', 'getTeamParticipations', 'getRecommendations',
    'getRelatedNews', 'getRating',
  ].map((name) => [name, jest.fn()]));
  return { __esModule: true, default: api, publicApi: api };
});

const missing = { response: { status: 404 } };
const kino = { _id: 'kino-id', slug: 'kino', title: 'Кино', name: 'Кино', modules: [], facts: {} };
let host;
let root;

function CurrentLocation() {
  const location = useLocation();
  const navigationType = useNavigationType();
  return <>
    <output data-location>{location.pathname}{location.search}{location.hash}|{navigationType}</output>
    <Link to="/kvn/teams/kino">Открыть Кино</Link>
    <Link to="#details" data-fragment>Открыть фрагмент</Link>
    <Link to="?from=menu" data-query>Изменить параметры</Link>
  </>;
}

beforeEach(() => {
  jest.clearAllMocks();
  publicApi.getTeam.mockImplementation((slug) => slug === 'kino'
    ? Promise.resolve({ data: kino }) : Promise.reject(missing));
  publicApi.getTeamByPath.mockRejectedValue(missing);
  publicApi.getRedirectLookup.mockResolvedValue({ data: { found: true, new_path: '/kvn/teams/kino' } });
  publicApi.getTeamMembers.mockResolvedValue({ data: [] });
  publicApi.getTeamProjects.mockResolvedValue({ data: { items: [] } });
  publicApi.getTeamParticipations.mockResolvedValue({ data: { seasons: [] } });
  publicApi.getRecommendations.mockResolvedValue({ data: { items: [] } });
  publicApi.getRelatedNews.mockResolvedValue({ data: { enabled: false, items: [] } });
  publicApi.getRating.mockResolvedValue({ data: { average: null, my_score: null, votes_count: 0 } });
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

async function mount(path, showTeamPath = null) {
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={[path]}>
        <CurrentLocation />
        <Routes>
          <Route path="/kvn/teams/:slug" element={<TeamDetailPage />} />
          <Route path="/shows/*" element={<TeamDetailPage showTeamPath={showTeamPath} />} />
        </Routes>
      </MemoryRouter>
    );
  });
}

test('opens the canonical KVN team after a missing alias, preserving query and fragment with replace', async () => {
  await mount('/kvn/teams/kino-bgu?from=archive#section-participations');

  expect(host.querySelector('[data-location]').textContent)
    .toBe('/kvn/teams/kino?from=archive#section-participations|REPLACE');
  expect(host.querySelector('h1').textContent).toContain('Кино');
  expect(host.textContent).not.toContain('Команда не найдена');
});

test('keeps the direct canonical team URL', async () => {
  await mount('/kvn/teams/kino');

  expect(host.querySelector('[data-location]').textContent).toBe('/kvn/teams/kino|POP');
  expect(host.querySelector('h1').textContent).toContain('Кино');
});

test('keeps the missing-team screen when lookup has no match', async () => {
  publicApi.getRedirectLookup.mockResolvedValue({ data: { found: false } });
  await mount('/kvn/teams/unknown');

  expect(host.querySelector('[data-location]').textContent).toBe('/kvn/teams/unknown|POP');
  expect(host.textContent).toContain('Команда не найдена');
});

test('does not redirect a KVN team when its request fails with a server error', async () => {
  publicApi.getTeam.mockRejectedValue({ response: { status: 500 } });
  await mount('/kvn/teams/kino-bgu');

  expect(host.querySelector('[data-location]').textContent).toBe('/kvn/teams/kino-bgu|POP');
  expect(host.textContent).toContain('Команда не найдена');
});

test('does not redirect a missing show team through a KVN alias', async () => {
  await mount('/shows/example/teams/kino-bgu', 'example/teams/kino-bgu');

  expect(host.querySelector('[data-location]').textContent).toBe('/shows/example/teams/kino-bgu|POP');
  expect(host.textContent).toContain('Команда не найдена');
});

test('keeps the missing-team screen if redirect lookup fails', async () => {
  publicApi.getRedirectLookup.mockRejectedValue(new Error('offline'));
  await mount('/kvn/teams/kino-bgu');

  expect(host.textContent).toContain('Команда не найдена');
  expect(host.querySelector('[data-location]').textContent).toBe('/kvn/teams/kino-bgu|POP');
});

test('does not follow a redirect pointing back to the same missing team', async () => {
  publicApi.getRedirectLookup.mockResolvedValue({ data: { found: true, new_path: '/kvn/teams/kino-bgu' } });
  await mount('/kvn/teams/kino-bgu');

  expect(host.textContent).toContain('Команда не найдена');
  expect(host.querySelector('[data-location]').textContent).toBe('/kvn/teams/kino-bgu|POP');
});

test.each([
  ['[data-fragment]', '/kvn/teams/kino#details|PUSH'],
  ['[data-query]', '/kvn/teams/kino?from=menu|PUSH'],
])('keeps an already loaded canonical team when only its location suffix changes: %s', async (selector, expected) => {
  await mount('/kvn/teams/kino');
  publicApi.getTeam.mockRejectedValue(missing);
  publicApi.getRedirectLookup.mockResolvedValue({ data: { found: false } });
  await act(async () => host.querySelector(selector).click());

  expect(host.querySelector('[data-location]').textContent).toBe(expected);
  expect(host.querySelector('h1')?.textContent).toContain('Кино');
});

test('ignores an alias lookup that finishes after navigation to the canonical team', async () => {
  let finishLookup;
  publicApi.getRedirectLookup.mockReturnValue(new Promise((resolve) => { finishLookup = resolve; }));
  await mount('/kvn/teams/kino-bgu');
  await act(async () => host.querySelector('a[href="/kvn/teams/kino"]').click());
  await act(async () => finishLookup({ data: { found: true, new_path: '/kvn/teams/wrong' } }));

  expect(host.querySelector('[data-location]').textContent).toBe('/kvn/teams/kino|PUSH');
  expect(host.querySelector('h1').textContent).toContain('Кино');
});
