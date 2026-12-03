import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { Link, MemoryRouter, Route, Routes, useLocation, useNavigationType } from 'react-router-dom';
import SectionDetailPage from './SectionDetailPage';
import publicApi from '../utils/api';

jest.mock('../utils/api', () => ({
  __esModule: true,
  default: {
    getKvnByPath: jest.fn(), getSectionByPath: jest.fn(), getRedirectLookup: jest.fn(),
  },
}));

let host;
let root;
let savedConsoleError;

function CurrentLocation() {
  const location = useLocation();
  const type = useNavigationType();
  return <>
    <output data-location>{location.pathname}{location.search}{location.hash}|{type}</output>
    <Link to="/kvn/teams/kino">Открыть Кино</Link>
    <Link to="?from=menu#fresh" data-suffix>Изменить параметры</Link>
  </>;
}

beforeEach(() => {
  jest.clearAllMocks();
  const missing = { response: { status: 404 } };
  publicApi.getKvnByPath.mockRejectedValue(missing);
  publicApi.getSectionByPath.mockRejectedValue(missing);
  publicApi.getRedirectLookup.mockResolvedValue({ data: { found: true, new_path: '/kvn/teams/kino' } });
  savedConsoleError = console.error;
  jest.spyOn(console, 'error').mockImplementation((...args) => {
    if (args[0] !== 'Error fetching section:') savedConsoleError(...args);
  });
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(async () => {
  await act(async () => root.unmount());
  console.error.mockRestore();
  host.remove();
});

async function mount(path) {
  await act(async () => {
    root.render(<MemoryRouter initialEntries={[path]}>
      <CurrentLocation />
      <Routes>
        <Route path="/kvn/teams/:slug" element={<h1>Кино</h1>} />
        <Route path="*" element={<SectionDetailPage />} />
      </Routes>
    </MemoryRouter>);
  });
}

test.each(['/kvn/team/kino-bgu.html', '/team/kino-bgu.html'])(
  'preserves query and fragment when redirecting the legacy URL %s', async (path) => {
    await mount(`${path}?from=archive#section-participations`);
    expect(host.querySelector('[data-location]').textContent)
      .toBe('/kvn/teams/kino?from=archive#section-participations|REPLACE');
    expect(host.querySelector('h1').textContent).toBe('Кино');
  }
);

test('ignores a legacy lookup that finishes after leaving the old page', async () => {
  let finishLookup;
  const lookup = new Promise((resolve) => { finishLookup = resolve; });
  publicApi.getRedirectLookup.mockReturnValue(lookup);
  await mount('/team/kino-bgu.html');
  await act(async () => host.querySelector('a[href="/kvn/teams/kino"]').click());
  await act(async () => finishLookup({ data: { found: true, new_path: '/kvn/teams/wrong' } }));

  expect(host.querySelector('[data-location]').textContent).toBe('/kvn/teams/kino|PUSH');
});

test('uses current query and fragment if they change while the lookup is pending', async () => {
  let finishLookup;
  const lookup = new Promise((resolve) => { finishLookup = resolve; });
  publicApi.getRedirectLookup.mockReturnValue(lookup);
  await mount('/team/kino-bgu.html?from=archive');
  await act(async () => host.querySelector('[data-suffix]').click());
  await act(async () => finishLookup({ data: { found: true, new_path: '/kvn/teams/kino' } }));

  expect(host.querySelector('[data-location]').textContent)
    .toBe('/kvn/teams/kino?from=menu#fresh|REPLACE');
});

test('keeps the missing-section screen when lookup has no match', async () => {
  publicApi.getRedirectLookup.mockResolvedValue({ data: { found: false } });
  await mount('/team/unknown.html');

  expect(host.querySelector('[data-location]').textContent).toBe('/team/unknown.html|POP');
  expect(host.textContent).toContain('Раздел не найден');
});
