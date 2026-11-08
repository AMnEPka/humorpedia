import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import PersonDetailPage from './PersonDetailPage';
import publicApi from '../utils/api';
import { DesignPilotFrame, DesignPilotProvider } from '../design-p4/DesignPilot';

jest.mock('../components/RatingCard', () => () => <div aria-label="Оценка человека" />);
jest.mock('../components/RelatedNews', () => () => null);
jest.mock('../components/RelatedArticles', () => () => null);

jest.mock('../utils/api', () => ({
  __esModule: true,
  default: { getPerson: jest.fn(), getPersonCareer: jest.fn(), getPersonShows: jest.fn() },
}));

let host;
let root;

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});

const personFixture = {
  _id: 'person-1', slug: 'komik', title: 'Комик', tags: ['Комик'],
  facts: { 'Место рождения': 'Москва' }, social_links: { website: 'https://example.org' },
  modules: [
    { id: 'facts', type: 'facts_table', visible: true, order: 0 },
    { id: 'social', type: 'social_links', visible: true, order: 1 },
    { id: 'tags', type: 'tags_cloud', visible: true, order: 2 },
    { id: 'bio', type: 'text_block', visible: true, order: 3, data: { title: 'Биография', content: '<p>Текст статьи</p>' } },
  ],
};

test('pilot places tags directly after breadcrumbs and controls after biographical data before the article', async () => {
  publicApi.getPerson.mockResolvedValue({ data: personFixture });
  publicApi.getPersonCareer.mockResolvedValue({ data: { teams: [], roles: [] } });
  publicApi.getPersonShows.mockResolvedValue({ data: { items: [] } });
  await act(async () => root.render(<MemoryRouter initialEntries={['/people/komik?design=p4']}><DesignPilotProvider><DesignPilotFrame><PersonDetailPage /></DesignPilotFrame></DesignPilotProvider></MemoryRouter>));
  const breadcrumbs = host.querySelector('[aria-label="Путь к странице"]');
  expect(breadcrumbs.nextElementSibling.getAttribute('aria-label')).toBe('Теги');
  const anchor = host.querySelector('.hp-p4-person-supplement-anchor');
  expect(anchor.previousElementSibling.querySelector('[aria-label="Биографические данные"]')?.textContent).toContain('Москва');
  expect(anchor.querySelector('[aria-label="Социальные сети"]')).not.toBeNull();
  expect(anchor.querySelector('[aria-label="Оценка человека"]')).not.toBeNull();
  expect(host.querySelectorAll('[aria-label="Оценка человека"]')).toHaveLength(1);
  expect(host.querySelector('.hp-p4-person-main').contains(host.querySelector('[aria-label="Теги"]'))).toBe(false);
});

test('preview retains the classic placement without requiring a pilot rail target', async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={['/people/komik?design=p4']}><DesignPilotProvider><PersonDetailPage preview previewDocument={personFixture} /></DesignPilotProvider></MemoryRouter>));
  expect(host.querySelector('.hp-p4-person-profile').contains(host.querySelector('[aria-label="Социальные сети"]'))).toBe(true);
  expect(host.querySelector('.hp-p4-person-main').contains(host.querySelector('[aria-label="Теги"]'))).toBe(true);
  expect(host.querySelector('.hp-p4-person-supplement-anchor')).toBeNull();
  expect(publicApi.getPerson).not.toHaveBeenCalled();
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
  jest.clearAllMocks();
});

test('renders preview appearance relations using the public show card contract without API calls', async () => {
  const relations = [{
    id: 'appearance-1',
    kind: 'appearance',
    achievement: 'winner',
    target: { type: 'show', slug: 'show-title', path: 'league/show-title' },
  }];
  await act(async () => root.render(
    <MemoryRouter>
      <PersonDetailPage preview previewDocument={{ title: 'Комик', slug: 'komik', modules: [] }} previewRelations={relations} />
    </MemoryRouter>,
  ));

  expect(host.textContent).toContain('Участие в других проектах');
  expect(host.textContent).toContain('Победитель проекта «show-title»');
  expect(host.querySelector('a[href="/shows/league/show-title"]')).not.toBeNull();
  expect(publicApi.getPersonShows).not.toHaveBeenCalled();
  expect(publicApi.getPersonCareer).not.toHaveBeenCalled();
  expect(publicApi.getPerson).not.toHaveBeenCalled();
});
