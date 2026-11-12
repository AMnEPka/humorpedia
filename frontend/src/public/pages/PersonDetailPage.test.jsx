import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import PersonDetailPage from './PersonDetailPage';
import publicApi from '../utils/api';
import { DesignPilotFrame, DesignPilotProvider } from '../design-p4/DesignPilot';

jest.mock('../components/RelatedNews', () => () => null);
jest.mock('../components/RelatedArticles', () => () => null);

jest.mock('../utils/api', () => ({
  __esModule: true,
  default: { getPerson: jest.fn(), getPersonCareer: jest.fn(), getPersonShows: jest.fn(), getRating: jest.fn() },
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
  _id: 'person-1', slug: 'komik', title: 'Комик', tags: ['Комик', 'КВН', 'Шоу', 'Юмор'],
  seo: { meta_description: 'Текст статьи' },
  facts: { 'Место рождения': 'Москва' }, social_links: { website: 'https://example.org' },
  modules: [
    { id: 'facts', type: 'facts_table', visible: true, order: 0 },
    { id: 'social', type: 'social_links', visible: true, order: 1 },
    { id: 'tags', type: 'tags_cloud', visible: true, order: 2 },
    { id: 'bio', type: 'text_block', visible: true, order: 3, data: { title: 'Биография', content: '<p>Текст статьи</p>' } },
    { id: 'family', type: 'text_block', visible: true, order: 4, data: { title: 'Личная жизнь', content: '<p id="family-note">Семья</p>' } },
    { id: 'timeline', type: 'timeline', visible: true, order: 5, data: { events: [
      { year: '2020', title: 'Выступление', description: '<ul><li>Первый сезон</li></ul>' },
      { year: '2021', title: 'Победа' },
    ] } },
  ],
};

test('P4 uses only timeline events in the inline contents and retains direct section links', async () => {
  const previousMatchMedia = window.matchMedia;
  let resize;
  window.matchMedia = query => ({
    matches: false,
    addEventListener: (_, listener) => { if (query === '(max-width: 900px)') resize = listener; },
    removeEventListener() {},
  });
  publicApi.getPerson.mockResolvedValue({ data: personFixture });
  publicApi.getPersonCareer.mockResolvedValue({ data: { teams: [], roles: [] } });
  publicApi.getPersonShows.mockResolvedValue({ data: { items: [] } });
  publicApi.getRating.mockResolvedValue({ data: { average: 8.33, votes_label: 'менее 50 голосов', my_score: 7 } });
  await act(async () => root.render(<MemoryRouter initialEntries={['/people/komik?design=p4']}><DesignPilotProvider><DesignPilotFrame><PersonDetailPage /></DesignPilotFrame></DesignPilotProvider></MemoryRouter>));
  const breadcrumbs = host.querySelector('[aria-label="Путь к странице"]');
  expect(breadcrumbs.nextElementSibling.getAttribute('aria-label')).toBe('Теги');
  const article = host.querySelector('article');
  const facts = host.querySelector('[aria-label="Биографические данные"]');
  const social = host.querySelector('[aria-label="Социальные сети"]');
  const [toc] = host.querySelectorAll('nav[aria-label="Оглавление"]');
  const rating = host.querySelector('[aria-label="Оценка страницы"]');
  expect(facts?.textContent).toContain('Москва');
  expect(toc).toBeTruthy();
  expect(facts.compareDocumentPosition(social) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(social.compareDocumentPosition(toc) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(toc.compareDocumentPosition(article) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(host.querySelector('.hp-p4-body--with-toc')).toBeNull();
  expect(host.querySelectorAll('[aria-label="Оценка страницы"]')).toHaveLength(1);
  expect(rating.textContent).toContain('8,33 из 10 · менее 50 голосов');
  expect(rating.querySelector('[aria-pressed="true"] [data-score]').dataset.score).toBe('7');
  expect(host.textContent.match(/Текст статьи/g)).toHaveLength(1);
  expect(article.querySelector('#biography #section-0')).not.toBeNull();
  expect(article.querySelector('#personal-life #section-1')).not.toBeNull();
  expect(article.querySelector('#timeline #timeline-2')).not.toBeNull();
  expect(article.querySelector('#timeline-2-event-0 ul li')?.textContent).toBe('Первый сезон');
  const tocLinks = [...toc.querySelectorAll('a')];
  expect(tocLinks.map(link => [link.textContent, link.hash])).toEqual([
    ['Выступление', '#timeline-2-event-0'], ['Победа', '#timeline-2-event-1'],
  ]);
  const hashAtScroll = jest.fn(() => window.location.hash);
  article.querySelector('#timeline-2-event-1').scrollIntoView = hashAtScroll;
  const routerState = { idx: 2, key: 'profile-key', usr: { origin: 'catalog' } };
  window.history.replaceState(routerState, '', '/');
  window.scrollY = 240;
  await act(async () => tocLinks[1].click());
  expect(hashAtScroll.mock.results.map(({ value }) => value)).toEqual(['#timeline-2-event-1']);
  expect(window.history.state).toEqual(routerState);
  expect(tocLinks[1].getAttribute('aria-current')).toBe('location');
  expect(document.activeElement.textContent).toBe('Победа');
  const scrollTo = jest.spyOn(window, 'scrollTo').mockImplementation(() => {});
  await act(async () => {
    const hashChanged = new Promise(resolve => window.addEventListener('hashchange', resolve, { once: true }));
    window.history.back();
    await hashChanged;
  });
  expect(window.location.hash).toBe('');
  expect(window.history.state).toMatchObject(routerState);
  expect(scrollTo).toHaveBeenCalledWith({ top: 240, behavior: 'instant' });
  scrollTo.mockRestore();
  window.scrollY = 0;
  await act(async () => resize({ matches: true }));
  expect(facts.compareDocumentPosition(toc) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(toc.compareDocumentPosition(social) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(host.querySelector('[aria-label="Оценка страницы"]')).toBe(rating);
  expect(publicApi.getRating).toHaveBeenCalledTimes(1);
  await act(async () => {
    window.history.replaceState(null, '', '#family-note');
    window.dispatchEvent(new HashChangeEvent('hashchange'));
  });
  expect(document.activeElement.id).toBe('family-note');
  window.history.replaceState(null, '', '/');
  window.matchMedia = previousMatchMedia;
});

test('preview retains the classic placement without requiring a pilot rail target', async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={['/people/komik?design=p4']}><DesignPilotProvider><PersonDetailPage preview previewDocument={personFixture} /></DesignPilotProvider></MemoryRouter>));
  expect(host.querySelector('.hp-p4-person-profile').contains(host.querySelector('[aria-label="Социальные сети"]'))).toBe(true);
  expect(host.querySelector('.hp-p4-person-main').contains(host.querySelector('[aria-label="Теги"]'))).toBe(true);
  expect(host.querySelector('.hp-person-profile-page')).toBeNull();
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
