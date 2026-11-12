import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import ShowDetailPage from './ShowDetailPage';
import { publicApi } from '../utils/api';
import { DesignPilotFrame, DesignPilotProvider } from '../design-p4/DesignPilot';

jest.mock('../utils/api', () => {
  const publicApi = { getShowByPath: jest.fn(), getRating: jest.fn() };
  return { __esModule: true, publicApi, default: publicApi };
});
jest.mock('../components/RelatedArticles', () => () => null);
jest.mock('../components/RelatedNews', () => () => null);
jest.mock('./TeamDetailPage', () => ({ showTeamPath }) => <p>{showTeamPath}</p>);

const show = {
  _id: 'show-1', slug: 'example', title: 'Шоу',
  children: [
    { _id: 'season-2', slug: 'season2', full_path: 'example/season2', title: 'Второй сезон' },
    { _id: 'season-1', slug: 'season1', full_path: 'example/season1', title: 'Первый сезон' },
  ],
  modules: [
    { id: 'facts', type: 'facts_table', order: 0 },
    { id: 'intro', type: 'text_block', order: 1, data: {
      content: '<p>Вступление</p>&lt;img src="/bad.jpg"&gt;<h3 id="old-prize">Главный приз шоу</h3><p id="prize-note">Приз</p>',
    } },
    { id: 'results', type: 'text_block', order: 2, data: {
      title: 'Сезоны шоу',
      content: '<table><tbody><tr><td>Сезон</td><td>Чемпионы</td></tr><tr><td>Первый</td><td>Артисты</td></tr></tbody></table>',
    } },
    { id: 'participants', type: 'participants', order: 3, data: {
      title: 'Основной состав шоу', items: [{ name: 'Участник', person_url: '/people/actor' }],
    } },
    { id: 'statistics', type: 'text_block', order: 4, data: { title: 'Личная статистика участников', content: '<p>Статистика</p>' } },
    { id: 'sorted', type: 'table', order: 5, data: {
      title: 'Подробная статистика участников', collapsed: true, sortable: true, headers: ['Имя', 'Участия'],
      rows: [['<a href="/people/z">Ада</a>', '4'], ['<a href="/people/a">Яна</a>', '17']],
    } },
    { id: 'episodes', type: 'text_block', order: 6, data: {
      title: 'Статистика выпусков: 1-й сезон (выпуски 1–14)', collapsed: true,
      content: '<table><tbody><tr><td>Выпуск</td><td>1</td></tr><tr><td><mark style="background-color:#bbf7d0;color:inherit">Победитель</mark></td></tr></tbody></table>',
    } },
  ],
};

let root;
let host;

beforeEach(() => {
  sessionStorage.clear();
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  publicApi.getShowByPath.mockResolvedValue({ data: show });
  publicApi.getRating.mockResolvedValue({ data: { average: 8.5, votes_label: 'менее 50 голосов' } });
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

async function mount(path) {
  await act(async () => root.render(<MemoryRouter initialEntries={[path]}>
    <DesignPilotProvider><DesignPilotFrame><Routes>
      <Route path="/shows/:slug" element={<ShowDetailPage />} />
      <Route path="/shows/:parentSlug/:childSlug" element={<ShowDetailPage />} />
      <Route path="/shows/:parentSlug/:childSlug/:grandchildSlug" element={<ShowDetailPage />} />
    </Routes></DesignPilotFrame></DesignPilotProvider>
  </MemoryRouter>));
}

async function open(details) {
  await act(async () => {
    details.open = true;
    details.dispatchEvent(new Event('toggle', { bubbles: true }));
  });
}

test('P4 renders populated show sections, numerically ordered seasons, and keeps source markup and links', async () => {
  await mount('/shows/example?design=p4');
  const article = host.querySelector('#show-content');
  const contents = host.querySelector('nav[aria-label="Оглавление"]');
  const rating = host.querySelector('[aria-label="Оценка страницы"]');
  expect(rating.compareDocumentPosition(contents) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect([...contents.querySelectorAll('a')].map(link => link.hash)).toEqual([
    '#seasons', '#prize', '#participants', '#participant-statistics', '#episodes',
  ]);
  expect([...article.querySelectorAll('#seasons a')].map(link => link.getAttribute('href'))).toEqual(['/shows/example/season1', '/shows/example/season2']);
  expect(article.querySelector('#seasons').textContent).toContain('Победители — Артисты');
  expect(article.querySelector('#prize #old-prize')).not.toBeNull();
  expect(article.querySelector('#prize #prize-note')).not.toBeNull();
  expect(article.textContent).toContain('<img src="/bad.jpg">');
  expect(article.querySelector('img')).toBeNull();
  expect(article.querySelector('#participants a').getAttribute('href')).toBe('/people/actor');
});

test('P4 lazily mounts archive disclosures and sorts numbers and the displayed names', async () => {
  await mount('/shows/example?design=p4');
  const participants = host.querySelector('#participant-statistics details');
  const episodes = host.querySelector('#episodes details');
  expect(participants.querySelector('table')).toBeNull();
  expect(episodes.querySelector('table')).toBeNull();
  expect(episodes.querySelector('summary').textContent).toContain('1-й сезон (выпуски 1–14)');
  await open(episodes);
  expect(episodes.querySelector('[aria-label="Выпуск 1"] table')).not.toBeNull();
  const winner = episodes.querySelector('mark');
  expect(winner.textContent).toBe('Победитель');
  expect(winner.style.backgroundColor).toBe('');
  await open(participants);
  const [name, count] = participants.querySelectorAll('th button');
  await act(async () => count.click());
  expect(count.closest('th').getAttribute('aria-sort')).toBe('descending');
  expect(participants.querySelector('tbody td:nth-child(2)').textContent).toBe('17');
  await act(async () => count.click());
  expect(count.closest('th').getAttribute('aria-sort')).toBe('ascending');
  expect(participants.querySelector('tbody td:nth-child(2)').textContent).toBe('4');
  await act(async () => name.click());
  expect(participants.querySelector('tbody a').textContent).toBe('Яна');
  expect(participants.querySelector('tbody a').getAttribute('href')).toBe('/people/a');
});

test.each(['/shows/example?design=classic', '/shows/example/season1?design=p4'])(
  'preserves existing template for %s',
  async path => {
    await mount(path);
    expect(host.querySelector('.hp-show-profile-page')).toBeNull();
    expect(host.querySelector('h1').textContent).toBe('Шоу');
  },
);

test('nested show-team route still uses the team renderer', async () => {
  await mount('/shows/example/teams/example-team?design=p4');
  expect(host.textContent).toContain('example/teams/example-team');
  expect(publicApi.getShowByPath).not.toHaveBeenCalled();
});
