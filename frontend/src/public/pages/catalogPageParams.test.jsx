import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import publicApi from '../utils/api';
import PeopleListPage from './PeopleListPage';
import TeamsListPage from './TeamsListPage';
import ShowsListPage from './ShowsListPage';
import { DesignPilotProvider } from '../design-p4/DesignPilot';
import { DESIGN_SESSION_KEY } from '../design-p4/pilotPreferences';
import { placeholderImageUrl } from '@/utils/media';

jest.mock('../utils/api', () => ({
  __esModule: true,
  default: {
    getPeople: jest.fn(),
    getTeamsByCategory: jest.fn(),
    getShows: jest.fn(),
  },
}));

const emptyList = { data: { items: [], total: 0, available_letters: [], filters: {} } };

let host;
let root;

beforeEach(() => {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  publicApi.getPeople.mockResolvedValue(emptyList);
  publicApi.getTeamsByCategory.mockResolvedValue(emptyList);
  publicApi.getShows.mockResolvedValue(emptyList);
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
  sessionStorage.removeItem(DESIGN_SESSION_KEY);
  jest.clearAllMocks();
});

const renderCatalog = async (path, route, Page) => {
  await act(async () => root.render(
    <MemoryRouter initialEntries={[path]}>
      <Routes><Route path={route} element={<Page />} /></Routes>
    </MemoryRouter>
  ));
};

test('people deep link sends structured filters to the API', async () => {
  await renderCatalog('/people?city=Томск&role=Комик&team=Прима&show=stand-up&sort=popular', '/people', PeopleListPage);
  expect(publicApi.getPeople).toHaveBeenCalledWith(expect.objectContaining({
    city: 'Томск', role: 'Комик', team: 'Прима', show: 'stand-up', sort: 'popular',
  }));
});

test('KVN team deep link sends league and year to the API', async () => {
  await renderCatalog('/teams?city=Томск&league=vl-kvn&year=2024&sort=popular', '/teams', TeamsListPage);
  expect(publicApi.getTeamsByCategory).toHaveBeenCalledWith('kvn', expect.objectContaining({
    city: 'Томск', league: 'vl-kvn', year: '2024', sort: 'popular',
  }));
});

test('the P4 team catalog shows a stable pattern for absent and failed images', async () => {
  const missing = { id: 'team-1', slug: 'without-image', title: 'Команда без фото' };
  const withImage = { id: 'team-2', slug: 'with-image', title: 'Команда с фото', logo: '/media/example.jpg' };
  publicApi.getTeamsByCategory.mockResolvedValue({ data: { ...emptyList.data, items: [missing, withImage], total: 2 } });
  await act(async () => root.render(<MemoryRouter initialEntries={['/teams?design=p4']}>
    <DesignPilotProvider><TeamsListPage /></DesignPilotProvider>
  </MemoryRouter>));
  const images = host.querySelectorAll('.hp-p4-catalog-media img');
  expect(images[0]?.getAttribute('src')).toBe(placeholderImageUrl(missing));
  expect(images[1]?.getAttribute('src')).toBe(withImage.logo);
  await act(async () => images[1].dispatchEvent(new Event('error')));
  expect(images[1].getAttribute('src')).toBe(placeholderImageUrl(withImage));
});

test('show deep link sends popularity sorting to the API', async () => {
  await renderCatalog('/shows?sort=popular', '/shows', ShowsListPage);
  expect(publicApi.getShows).toHaveBeenCalledWith(expect.objectContaining({ sort: 'popular' }));
});
