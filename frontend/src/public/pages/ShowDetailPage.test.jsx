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

test('former classic links show the same public design', async () => {
  await mount('/shows/example?design=classic');
  expect(host.querySelector('.hp-show-profile-page')).not.toBeNull();
  expect(host.querySelector('h1').textContent).toBe('Шоу');
});

test('P4 renders source content and navigation for a nested show section', async () => {
  await mount('/shows/example/rounds?design=p4');
  const page = host.querySelector('.hp-show-profile-page');
  expect(page.querySelector('h1').textContent).toBe('Шоу');
  expect(page.querySelector('#show-content').textContent).toContain('Вступление');
  expect(page.querySelector('a[href="/shows/example/season1"]')).not.toBeNull();
});

test('a season overview with “vs” in its title stays visible as editorial content', async () => {
  publicApi.getShowByPath.mockResolvedValue({ data: {
    title: 'Comedy Баттл', slug: 'season7',
    modules: [{ type: 'text_block', data: { title: 'Опыт vs Молодость', content: '<p>Описание всего сезона.</p>' } }],
  } });
  await mount('/shows/comedy-battle/season7?design=p4');
  expect(host.querySelector('.hp-show-season-page')).toBeNull();
  expect(host.querySelector('#show-content').textContent).toContain('Описание всего сезона.');
});

test('nested show-team route still uses the team renderer', async () => {
  await mount('/shows/example/teams/example-team?design=p4');
  expect(host.textContent).toContain('example/teams/example-team');
  expect(publicApi.getShowByPath).not.toHaveBeenCalled();
});

test('P4 season derives safe facts, opens the final, and preserves nested game content and neighboring routes', async () => {
  const scores = (home, homeScore, away, awayScore) => `
    <table><tbody>
      <tr><td>Команда</td><td>Итого</td></tr>
      <tr><td>${home}</td><td>${homeScore}</td></tr>
      <tr><td>${away}</td><td>${awayScore}</td></tr>
    </tbody></table>`;
  const season = {
    _id: 'test-season', slug: 'season4', title: 'Четвёртый сезон',
    breadcrumbs: [{ title: 'Импровизация. Команды', path: '/shows/improv-teams' }],
    facts: { Платформа: '<a href="/articles/channel">Канал</a>' },
    modules: [
      { id: 'poster', type: 'poster_photo', order: 0 },
      { id: 'overview', type: 'text_block', order: 1, data: { content: `
        <div>Рефери всех игр сезона – &lt;img src="/invalid.jpg"&gt;.</div>
        <p>Игры состоялись в 2022 году.</p>
        <h3>Команды</h3><ul><li>Альфа</li><li><a href="/shows/improv-teams/teams/beta">Бета</a></li></ul>` } },
      { id: 'round', type: 'text_block', order: 2, data: { title: '1/8 финала', content: `
        <div><div><strong>«Альфа» (Астрахань) : «Бета» (Казань)</strong></div>
          <p>Судьи: Иван Иванов</p><a href="https://example.org/game">Видео игры</a>
          ${scores('Альфа', 81, 'Бета', 58)}
          <p id="mvp">MVP первой игры</p>
          <div><strong>«Бета» (Казань) 3 : 2 «Альфа» (Астрахань)</strong>
            ${scores('Бета', 3, 'Альфа', 2)}
          </div>
        </div>` } },
      { id: 'final', type: 'text_block', order: 3, data: { title: 'Финал', content: `
        <strong>«Альфа» (Астрахань) 94 : 98 «Бета» (Казань)</strong>
        ${scores('Альфа', 94, 'Бета', 98)}` } },
    ],
  };
  publicApi.getShowByPath.mockImplementation(path => Promise.resolve({ data: path === 'improv-teams' ? { children: [
    { full_path: 'improv-teams/season1' }, { full_path: 'improv-teams/season3' }, { full_path: 'improv-teams/rounds' },
    { full_path: 'different-show/season5' },
  ] } : season }));
  await mount('/shows/improv-teams/season4?design=p4');

  const profile = host.querySelector('.hp-show-season-page');
  const facts = profile.querySelector('.hp-team-facts');
  expect(facts.textContent).toContain('Рефери<img src="/invalid.jpg">');
  expect(facts.querySelector('img')).toBeNull();
  expect(facts.querySelector('a').getAttribute('href')).toBe('/articles/channel');
  expect(profile.querySelector('img')).toBeNull();
  const article = profile.querySelector('article');
  expect(article.querySelector('.hp-season-winner-name a').getAttribute('href')).toBe('/shows/improv-teams/teams/beta');
  expect(article.querySelector('.hp-season-winner-detail').textContent).toContain('98 : 94');
  const neighbors = article.querySelector('nav[aria-label="Соседние сезоны"]');
  expect([...neighbors.querySelectorAll('a')].map(link => link.getAttribute('href'))).toEqual(['/shows/improv-teams/season3']);
  const round = article.querySelector('#eighth');
  expect([...round.querySelectorAll('summary')].map(row => row.textContent)).toEqual(['Альфа — Бета81 : 58', 'Бета — Альфа3 : 2']);
  expect(round.querySelector('table')).toBeNull();
  await open(round.querySelector('details'));
  expect(round.querySelector('#mvp').textContent).toBe('MVP первой игры');
  expect(round.querySelector('a[href="https://example.org/game"]')).not.toBeNull();
  expect(article.querySelector('#final details').open).toBe(true);
  expect(article.querySelector('#final th[scope="col"]').textContent).toBe('Команда');
  expect(article.querySelector('#final [data-winner]').textContent).toContain('Бета');
  await act(async () => article.querySelector('a[href="#final"]').click());
  expect(window.location.hash).toBe('#final');
  expect(document.activeElement.id).toBe('final-title');
  window.history.replaceState(null, '', '/');
});
