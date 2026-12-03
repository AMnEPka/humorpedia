/** @jest-environment node */

import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import CitiesListPage from './CitiesListPage';
import PeopleListPage from './PeopleListPage';
import TeamsListPage from './TeamsListPage';
import ShowsListPage from './ShowsListPage';

jest.mock('../utils/api', () => ({
  __esModule: true,
  default: {
    getCities: jest.fn(),
    getPeople: jest.fn(),
    getTeamsByCategory: jest.fn(),
    getShows: jest.fn(),
  },
}));

const renderPage = (Page, path) => renderToStaticMarkup(
  <MemoryRouter initialEntries={[path]}>
    <Page />
  </MemoryRouter>
);

test('geography provides both text and alphabet search', () => {
  const html = renderPage(CitiesListPage, '/city');

  expect(html).toContain('href="/"');
  expect(html).toContain('>Главная</a>');
  expect(html).toContain('<li aria-current="page">География</li>');
  expect(html).toContain('placeholder="Поиск города"');
  expect(html).toContain('aria-label="Фильтр по первой букве"');
});

test('geography keeps legacy search URLs readable', () => {
  const html = renderPage(CitiesListPage, '/city?search=Белгород');

  expect(html).toContain('value="Белгород"');
});

test.each([
  ['people', PeopleListPage, '/people', 'Поиск по имени человека'],
  ['KVN teams', TeamsListPage, '/kvn/teams', 'Поиск по названию команды'],
  ['shows', ShowsListPage, '/shows', 'Поиск по названию шоу'],
])('%s provide both text and alphabet search', (_name, Page, path, placeholder) => {
  const html = renderPage(Page, path);

  expect(html).toContain('aria-label="Фильтр по первой букве"');
  expect(html).toContain(`placeholder="${placeholder}"`);
});

test('teams list highlights KVN and Stars first and omits removed categories', () => {
  const html = renderPage(TeamsListPage, '/kvn/teams');

  expect(html).toContain('aria-label="Проекты команд"');
  expect(html).toContain('aria-current="page"');
  expect(html.indexOf('href="/teams"')).toBeLessThan(html.indexOf('href="/teams/zvezdy-ntv"'));
  expect(html.indexOf('href="/teams/zvezdy-ntv"')).toBeLessThan(html.indexOf('aria-label="Ретро-шоу"'));
  expect(html.indexOf('value="liga-gorodov"')).toBeLessThan(html.indexOf('value="igra"'));
  expect(html.indexOf('value="igra"')).toBeLessThan(html.indexOf('value="improv-teams"'));
  expect(html).toContain('aria-label="Ретро-шоу"');
  expect(html).toContain('value="liga-gorodov"');
  expect(html).toContain('value="improv-teams"');
  expect(html).not.toContain('href="/teams/superliga"');
  expect(html).not.toContain('href="/teams/ls"');
});

test('team category links keep compatible catalog filters in the URL', () => {
  const html = renderPage(TeamsListPage, '/teams?q=Прима&city=Томск&league=vl-kvn&page=2');

  expect(html).toContain('href="/teams/zvezdy-ntv?q=%D0%9F%D1%80%D0%B8%D0%BC%D0%B0&amp;city=%D0%A2%D0%BE%D0%BC%D1%81%D0%BA"');
  expect(html).not.toContain('league=vl-kvn');
});
