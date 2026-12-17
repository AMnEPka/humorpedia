import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import publicApi from '../utils/api';
import PeopleListPage from './PeopleListPage';
import TeamsListPage from './TeamsListPage';
import ShowsListPage from './ShowsListPage';
import { DesignPilotProvider } from '../design-p4/DesignPilot';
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
  sessionStorage.removeItem('humorpedia.public-design');
  jest.clearAllMocks();
});

function CurrentSearch() {
  return <output data-testid="current-search">{useLocation().search}</output>;
}

const renderCatalog = async (path, route, Page) => {
  await act(async () => root.render(
    <MemoryRouter initialEntries={[path]}>
      <Routes><Route path={route} element={<Page />} /></Routes>
      <CurrentSearch />
    </MemoryRouter>
  ));
};

test('people deep link sends structured filters to the API', async () => {
  await renderCatalog('/people?city=Томск&role=Комик&team=Прима&show=stand-up&sort=popular', '/people', PeopleListPage);
  expect(publicApi.getPeople).toHaveBeenCalledWith(expect.objectContaining({
    city: 'Томск', role: 'Комик', team: 'Прима', show: 'stand-up', sort: 'popular',
  }));
});

test('the P4 people catalog uses the shared search and respects role deep links', async () => {
  const withoutPhoto = { id: '2', slug: 'no-photo', title: 'Человек без фото' };
  publicApi.getPeople.mockResolvedValue({ data: { ...emptyList.data,
    items: [{ id: '1', slug: 'ekaterina-morgunova', title: 'Екатерина Моргунова', photo: '/media/morgunova.jpg' }, withoutPhoto],
    total: 2, filters: { roles: [{ value: 'Комик', label: 'Комик' }] },
  } });
  await act(async () => root.render(<MemoryRouter initialEntries={['/people?design=p4&q=Моргунова&role=Комик']}>
    <DesignPilotProvider><PeopleListPage /></DesignPilotProvider>
  </MemoryRouter>));

  expect(host.querySelector('#catalog-filter-role').value).toBe('Комик');
  const grid = host.querySelector('.hp-p4-catalog-grid');
  expect(grid.querySelector('a[href="/people/ekaterina-morgunova"] h2')?.textContent).toBe('Екатерина Моргунова');
  const images = [...grid.querySelectorAll('.hp-p4-catalog-media img')];
  expect(images.map(img => img.getAttribute('src'))).toEqual(['/media/morgunova.jpg', placeholderImageUrl(withoutPhoto)]);
  const toggle = host.querySelector('[aria-controls="p4-people-filters"]');
  const filters = host.querySelector('#p4-people-filters');
  expect(filters.hidden).toBe(false);
  await act(async () => toggle.click());
  expect(filters.hidden).toBe(true);
  await act(async () => toggle.click());
  expect(filters.hidden).toBe(false);
  expect(filters.querySelector('#catalog-filter-team')).not.toBeNull();
  expect(publicApi.getPeople).toHaveBeenCalledWith(expect.objectContaining({ search: 'Моргунова', role: 'Комик' }));
  const search = host.querySelector('.hp-p4-search-form');
  expect(search?.querySelector('[type=submit] img')?.getAttribute('src')).toBe('/design-p4/search-mark.svg');
  await act(async () => search.querySelector('button[type=button]').click());
  expect(publicApi.getPeople).toHaveBeenLastCalledWith(expect.objectContaining({ search: undefined }));
  expect(search.querySelector('input')).toBe(document.activeElement);
});

test.each([
  ['/people?role=Комик', {}],
  ['/people?role=Комик&q=Иван&letter=И&city=Томск&team=Прима&show=stand-up&sort=alphabet&page=3&design=p4&source=saved',
    { q: 'Иван', letter: 'И', design: 'p4', source: 'saved' }],
])('people role deep link %s exposes the selected role and removes it with the catalog reset', async (path, remaining) => {
  await renderCatalog(path, '/people', PeopleListPage);

  const filters = host.querySelector('#p4-people-filters');
  expect(filters.hidden).toBe(false);
  const role = filters.querySelector('#catalog-filter-role');
  expect(role.value).toBe('Комик');
  expect(role.options[role.selectedIndex].textContent).toBe('Комик');
  const reset = [...filters.querySelectorAll('button')].find(button => button.textContent === 'Сбросить фильтры');
  expect(reset).toBeDefined();
  await act(async () => reset.click());

  const params = new URLSearchParams(host.querySelector('[data-testid="current-search"]').textContent);
  expect(Object.fromEntries(params)).toEqual(remaining);
  expect(host.querySelector('#catalog-filter-role')).toBeNull();
  expect(publicApi.getPeople).toHaveBeenLastCalledWith(expect.objectContaining({ role: undefined, skip: 0 }));
});

test('people catalog keeps the default filter set when the URL has no role', async () => {
  publicApi.getPeople.mockResolvedValue({ data: { ...emptyList.data, filters: { roles: [{ value: 'Комик', label: 'Комик' }] } } });
  await renderCatalog('/people', '/people', PeopleListPage);

  expect(host.querySelector('#catalog-filter-role')).toBeNull();
  expect(host.querySelector('#p4-people-filters').hidden).toBe(true);
});

test('KVN team deep link sends league and year to the API', async () => {
  await renderCatalog('/teams?city=Томск&league=vl-kvn&year=2024&sort=popular', '/teams', TeamsListPage);
  expect(publicApi.getTeamsByCategory).toHaveBeenCalledWith('kvn', expect.objectContaining({
    city: 'Томск', league: 'vl-kvn', year: '2024', sort: 'popular',
  }));
});

test('applied team filters stay visible when collapsed and can be removed individually', async () => {
  publicApi.getTeamsByCategory.mockResolvedValue({ data: { ...emptyList.data,
    filters: { leagues: [{ value: 'vl-kvn', label: 'Высшая лига' }] } } });
  await renderCatalog('/teams?city=Томск&league=vl-kvn&year=2024&q=Три&letter=Т&sort=alphabet&page=2', '/teams', TeamsListPage);
  await act(async () => host.querySelector('[aria-controls="p4-teams-advanced-filters"]').click());
  const group = host.querySelector('[aria-label="Действующие фильтры"]');
  expect(group.closest('[hidden]')).toBeNull();
  expect(group.textContent).toContain('Высшая лига');
  expect(group.querySelectorAll('button')).toHaveLength(6);
  await act(async () => group.querySelector('[data-filter="league"]').click());
  const query = new URLSearchParams(host.querySelector('[data-testid="current-search"]').textContent);
  expect(Object.fromEntries(query)).toEqual({city: 'Томск', year: '2024', q: 'Три', letter: 'Т', sort: 'alphabet'});
  expect(publicApi.getTeamsByCategory).toHaveBeenLastCalledWith('kvn', expect.objectContaining({ league: undefined, skip: 0 }));
});

test('team filters ignore unrelated KVN parameters and default ordering in a show section', async () => {
  await renderCatalog('/teams/zvezdy-ntv?league=vl-kvn&year=2026&sort=popular', '/teams/:category', TeamsListPage);
  expect(host.querySelector('[aria-label="Действующие фильтры"]')).toBeNull();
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

test.each([
  ['/people', PeopleListPage, 'getPeople'],
  ['/teams', TeamsListPage, 'getTeamsByCategory'],
  ['/shows', ShowsListPage, 'getShows'],
])('catalog %s defaults to popularity and keeps an explicit alphabet choice', async (path, Page, method) => {
  await renderCatalog(path, path, Page);
  const lastArguments = () => publicApi[method].mock.calls.at(-1).at(-1);
  expect(lastArguments().sort).toBe('popular');
  const select = host.querySelector('#catalog-filter-sort');
  expect([...select.options].map(option => option.textContent)).toEqual(['По популярности', 'По алфавиту']);
  expect(select.options[select.selectedIndex].textContent).toBe('По популярности');

  await act(async () => {
    select.value = 'alphabet';
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await act(async () => select.closest('form').querySelector('button[type=submit]').click());
  expect(lastArguments().sort).toBeUndefined();
  const alphabetical = host.querySelector('#catalog-filter-sort');
  expect(alphabetical.options[alphabetical.selectedIndex].textContent).toBe('По алфавиту');

  await act(async () => {
    alphabetical.value = 'popular';
    alphabetical.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await act(async () => alphabetical.closest('form').querySelector('button[type=submit]').click());
  expect(lastArguments().sort).toBe('popular');
});

test('the P4 show catalog keeps filters and renders canonical links with contained posters', async () => {
  const withPoster = { id: 'show-1', slug: 'stars', full_path: 'zvezdy-ntv', title: 'Звёзды', poster: '/media/stars.png' };
  const missing = { id: 'show-2', slug: 'missing', title: 'Шоу без постера' };
  publicApi.getShows.mockResolvedValue({ data: { ...emptyList.data, items: [withPoster, missing], total: 2, available_letters: ['З'] } });
  await act(async () => root.render(<MemoryRouter initialEntries={['/shows?design=p4&sort=popular&q=Звёзды']}>
    <DesignPilotProvider><ShowsListPage /></DesignPilotProvider>
  </MemoryRouter>));

  expect(host.querySelector('h1').textContent).toBe('Шоу');
  expect(host.querySelector('.hp-p4-catalog-grid a').getAttribute('href')).toBe('/shows/zvezdy-ntv');
  const posters = host.querySelectorAll('.hp-p4-catalog-media img');
  expect(posters[0].getAttribute('src')).toBe(withPoster.poster);
  expect(posters[1].getAttribute('src')).toBe(placeholderImageUrl(missing));
  await act(async () => posters[0].dispatchEvent(new Event('error')));
  expect(posters[0].getAttribute('src')).toBe(placeholderImageUrl(withPoster));
  const filters = host.querySelector('[aria-controls="p4-shows-filters"]');
  expect(filters.getAttribute('aria-expanded')).toBe('true');
  await act(async () => filters.click());
  expect(host.querySelector('#p4-shows-filters').hidden).toBe(true);

  const search = host.querySelector('.hp-p4-search-form');
  expect(search.querySelector('[type=submit] img').getAttribute('src')).toBe('/design-p4/search-mark.svg');
  await act(async () => search.querySelector('button[type=button]').click());
  expect(publicApi.getShows).toHaveBeenLastCalledWith(expect.objectContaining({ search: undefined, sort: 'popular' }));
});
