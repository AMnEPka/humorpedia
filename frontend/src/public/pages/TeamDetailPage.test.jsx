import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import TeamDetailPage from './TeamDetailPage';
import publicApi from '../utils/api';
import { DesignPilotProvider } from '../design-p4/DesignPilot';

jest.mock('../utils/api', () => {
  const api = {
    getTeam: jest.fn(), getTeamByPath: jest.fn(), getTeamMembers: jest.fn(), getTeamProjects: jest.fn(),
    getTeamParticipations: jest.fn(), getRating: jest.fn(), getRelatedNews: jest.fn(), getRecommendations: jest.fn(),
  };
  return { __esModule: true, default: api, publicApi: api };
});
jest.mock('../utils/share', () => ({ sharePage: jest.fn() }));

let host;
let root;

beforeEach(() => {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  publicApi.getTeamProjects.mockResolvedValue({ data: { items: [] } });
  publicApi.getTeamParticipations.mockResolvedValue({ data: { seasons: [] } });
  publicApi.getRating.mockResolvedValue({ data: { average: null, my_score: null } });
  publicApi.getRelatedNews.mockResolvedValue({ data: { enabled: false } });
  publicApi.getRecommendations.mockResolvedValue({ data: { items: [] } });
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
  sessionStorage.clear();
  jest.clearAllMocks();
});

test('renders preview membership relations through the normal roster card without API calls', async () => {
  const relations = [
    { id: 'member-current', kind: 'membership', name: 'Антон', target: { type: 'person', slug: 'anton' }, roles: ['капитан'], from_year: 2020 },
    { id: 'member-former', kind: 'membership', name: 'Сергей', roles: ['игрок'], to_year: 2019 },
  ];
  await act(async () => root.render(
    <MemoryRouter>
      <TeamDetailPage preview previewDocument={{ title: 'Команда', slug: 'komanda', modules: [], facts: {} }} previewRelations={relations} />
    </MemoryRouter>,
  ));

  expect(host.textContent).toContain('Состав команды');
  expect(host.querySelector('a[href="/people/anton"]')?.textContent).toContain('Антон');
  expect(host.textContent).toContain('Бывшие участники');
  expect(host.textContent).toContain('Сергей');
  expect(publicApi.getTeamMembers).not.toHaveBeenCalled();
  expect(publicApi.getTeam).not.toHaveBeenCalled();
});

function textModule(id, title, content) {
  return { id, type: 'text_block', data: { title, content } };
}

async function renderPilot(team, members) {
  const path = team.show_id ? '/shows/zvezdy-ntv/teams/soyuz' : `/kvn/teams/${team.slug}`;
  publicApi.getTeam.mockResolvedValue({ data: team });
  publicApi.getTeamByPath.mockResolvedValue({ data: team });
  publicApi.getTeamMembers.mockResolvedValue({ data: members });
  await act(async () => root.render(
    <MemoryRouter initialEntries={[`${path}?design=p4`]}>
      <DesignPilotProvider>
        <Routes>
          <Route path={team.show_id ? path : '/kvn/teams/:slug'}
            element={<TeamDetailPage showTeamPath={team.show_id ? path.slice('/shows/'.length) : null} />} />
        </Routes>
      </DesignPilotProvider>
    </MemoryRouter>,
  ));
}

test('P4 KVN teams show the rating, chronology, roster photos, and game links', async () => {
  publicApi.getRating.mockResolvedValue({
    data: { average: 7.9, votes_label: 'менее 50 голосов', my_score: null },
  });
  publicApi.getTeamParticipations.mockResolvedValue({ data: { seasons: [{
    _id: 'season', season_year: 2014, season_path: 'kvn/vl-kvn/vl-2014', is_champion: true,
    tournament: { title: 'Высшая лига' },
    games: [{ _id: 'game', game_id: 'final-id', game_name: 'Финал', stage_code: 'final', place: 1, total: 10.3 }],
  }] } });
  await renderPilot({
    _id: 'team', slug: 'soyuz', title: 'Союз', facts: { Город: 'Тюмень' }, tags: ['Союз'],
    modules: [
      { id: 'facts', type: 'facts_table' },
      textModule('lead', '', '<p>Команда из Тюмени.</p>'),
      { id: 'chronology', type: 'timeline', data: { events: [{ year: '2014', title: 'Победа' }] } },
      textModule('roster', 'Состав команды КВН', '<ul><li>Айдар Гараев</li></ul>'),
      textModule('history', 'История команды', '<p>Текст истории.</p>'),
      textModule('projects', 'Сторонние проекты команды после/во время игры в КВН', '<p>Студия Союз.</p>'),
      textModule('empty', 'Пустой блок', '<p><br></p>'),
    ],
  }, {
    total: 1, roster_blocks: [{ module_id: 'roster', complete: true }],
    current: [{ _id: 'member', person_name: 'Айдар Гараев', person: { slug: 'ajdar-garaev', photo: { url: '/media/aidar.jpg' } } }],
  });

  const toc = host.querySelector('nav[aria-label="Оглавление"]');
  expect([...toc.querySelectorAll('a')].map(a => a.getAttribute('href'))).toEqual(['#roster', '#history', '#projects', '#results']);
  expect(host.querySelector('#team-content > :first-child').textContent).toBe('Команда из Тюмени.');
  expect(host.querySelector('#roster img').getAttribute('src')).toBe('/media/aidar.jpg');
  expect(host.querySelector('.hp-team-lead').nextElementSibling.id).toBe('timeline');
  expect(host.querySelector('#timeline').nextElementSibling.id).toBe('roster');
  expect(host.querySelector('#history #timeline')).toBeNull();
  expect(host.querySelector('#projects-title').textContent).toBe('Сторонние проекты');
  expect(host.querySelector('#results-title').textContent).toBe('Игры и сезоны');
  expect(host.querySelector('#results a[href="/kvn/vl-kvn/vl-2014"]')).not.toBeNull();
  await act(async () => host.querySelector('#results button[aria-expanded]').click());
  expect(host.querySelector('#results .hp-team-games tbody tr').textContent).toContain('Победа · 10,3 б.');
  expect(host.querySelector('#results .hp-team-games tbody a').getAttribute('href')).toBe('/kvn/vl-kvn/vl-2014#game-final-id');
  const rating = host.querySelector('.hp-team-rating-summary');
  expect(rating.textContent).toBe('7,9 из 10 · менее 50 голосов');
  expect(rating.nextElementSibling.querySelectorAll('button')).toHaveLength(10);
});

test('every KVN team keeps history continuation together after chronology and roster', async () => {
  publicApi.getTeamParticipations.mockResolvedValue({ data: { seasons: [{
    _id: 'season', season_year: 2001, season_path: 'kvn/vl-kvn/vl-2001',
  }] } });
  await renderPilot({
    _id: 'kvartal', slug: 'another-kvn-team', title: 'Другая команда КВН', modules: [
      textModule('intro', '', '<p>Вступление.</p>'),
      { id: 'chronology', type: 'timeline', data: { events: [{ year: '1998', title: 'Дебют' }] } },
      textModule('roster', 'Состав команды', '<p>Участник.</p>'),
      textModule('history', 'История команды', '<h3>Неудачный дебют</h3><p>Начало истории.</p>'),
      textModule('history-table', '', '<table><tbody><tr><td>Итоги дебюта</td></tr></tbody></table>'),
      textModule('history-continuation', '', '<h3>Три сезона в открытой украинской лиге</h3><p>Продолжение истории.</p>'),
      textModule('team-projects', 'Сторонние проекты команды после/во время игры в КВН', '<p>Студия Квартал-95.</p>'),
      textModule('unrelated', '', '<p>Отдельное примечание.</p>'),
    ],
  }, {});

  const article = host.querySelector('#team-content');
  expect(article.querySelector('.hp-team-lead').nextElementSibling.id).toBe('timeline');
  expect(article.querySelector('#timeline').nextElementSibling.id).toBe('roster');
  const history = article.querySelector('#history');
  expect(history.querySelector('h2').textContent).toBe('История команды');
  expect([...history.querySelectorAll('h3, td')].map(element => element.textContent)).toEqual([
    'Неудачный дебют', 'Итоги дебюта', 'Три сезона в открытой украинской лиге',
  ]);
  expect(history.querySelector('#section-history-continuation').textContent).toContain('Продолжение истории.');
  expect(history.nextElementSibling.id).toBe('projects');
  expect(article.querySelectorAll('[id="section-team-projects"]')).toHaveLength(1);
  expect(article.querySelector('#section-unrelated').parentElement).toBe(article);
  const toc = host.querySelector('nav[aria-label="Оглавление"]');
  expect([...toc.querySelectorAll('a')].map(a => [a.getAttribute('href'), a.textContent])).toEqual([
    ['#roster', 'Состав команды'], ['#history', 'История команды'],
    ['#projects', 'Сторонние проекты'], ['#results', 'Игры и сезоны'],
  ]);
});

test('a KVN team without an intro keeps its first untitled history continuation in history only', async () => {
  await renderPilot({ _id: 'no-intro', slug: 'no-intro', title: 'Команда без вступления',
    description: 'Краткое описание вместо вступления.', modules: [
      textModule('roster', 'Состав команды', '<p>Участник команды.</p>'),
      textModule('history-opening', 'История команды', '<p>Начало истории.</p>'),
      { id: 'chronology', type: 'timeline', data: { events: [{ year: '2000', title: 'Дебют' }] } },
      textModule('history-followup', '', '<p>Продолжение без собственного заголовка.</p>'),
    ] }, {});

  const article = host.querySelector('#team-content');
  expect(article.querySelector('.hp-team-lead').textContent).toBe('Краткое описание вместо вступления.');
  expect(article.querySelector('.hp-team-lead').nextElementSibling.id).toBe('timeline');
  expect(article.textContent.match(/Продолжение без собственного заголовка\./g)).toHaveLength(1);
  expect(article.querySelector('#history #section-history-followup').textContent).toBe('Продолжение без собственного заголовка.');
  expect(article.querySelector('#history #section-history-opening')).not.toBeNull();
});

test('KVN history continuation stops at visible standalone modules and keeps following notes separate', async () => {
  await renderPilot({ _id: 'boundaries', slug: 'boundaries', title: 'Границы истории', modules: [
    textModule('history-opening', 'История команды', '<p>Исторический рассказ.</p>'),
    textModule('history-followup', '', '<p>Непосредственное продолжение.</p>'),
    { id: 'standalone-table', type: 'table', visible: true, data: {
      title: 'Отдельная статистика', headers: ['Год'], rows: [['2001']], hasHeaders: true,
    } },
    textModule('post-table-note', '', '<p>Примечание к отдельной статистике.</p>'),
    textModule('archive', 'Архив команды', '<p>Самостоятельный архив.</p>'),
    textModule('post-archive-note', '', '<p>Примечание после архива.</p>'),
  ] }, {});

  const article = host.querySelector('#team-content');
  const history = article.querySelector('#history');
  expect(article.querySelector('.hp-team-lead')).toBeNull();
  expect(history.textContent).toContain('Непосредственное продолжение.');
  expect(history.textContent).not.toContain('Примечание к отдельной статистике.');
  expect(history.textContent).not.toContain('Примечание после архива.');
  expect(article.querySelector('#section-post-table-note').parentElement).toBe(article);
  expect(article.querySelector('#section-post-archive-note').parentElement).toBe(article);
  expect(article.textContent.match(/Примечание к отдельной статистике\./g)).toHaveLength(1);
  const table = [...article.querySelectorAll('table')].find(element => element.textContent.includes('2001'));
  const tableNote = article.querySelector('#section-post-table-note');
  expect(table.compareDocumentPosition(tableNote)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
});

test('an untitled note after a standalone KVN module cannot become the page intro', async () => {
  await renderPilot({ _id: 'table-first', slug: 'table-first', title: 'Таблица без вступления', modules: [
    { id: 'opening-table', type: 'table', visible: true, data: {
      title: 'Самостоятельная таблица', headers: ['Год'], rows: [['2002']], hasHeaders: true,
    } },
    textModule('table-note', '', '<p>Пояснение к самостоятельной таблице.</p>'),
  ] }, {});

  const article = host.querySelector('#team-content');
  expect(article.querySelector('.hp-team-lead')).toBeNull();
  const note = article.querySelector('#section-table-note');
  expect(note.parentElement).toBe(article);
  expect(article.querySelector('table').compareDocumentPosition(note)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
});

test('an initial KVN О команде block remains the lead and preserves its anchor', async () => {
  await renderPilot({ _id: 'named-intro', slug: 'named-intro', title: 'Именованное вступление', modules: [
    { id: 'chronology', type: 'timeline', data: { events: [{ year: '2003', title: 'Дебют' }] } },
    textModule('about', 'О команде', '<p>Настоящее вступление о команде.</p>'),
    textModule('legacy-note', '', '<p>Старая редакционная пометка.</p>'),
    textModule('history-opening', 'История команды', '<p>История команды.</p>'),
  ] }, {});

  const article = host.querySelector('#team-content');
  expect(article.querySelector('.hp-team-lead').textContent).toBe('Настоящее вступление о команде.');
  expect(article.querySelector('.hp-team-lead').id).toBe('section-about');
  expect(article.querySelector('.hp-team-lead').nextElementSibling.id).toBe('timeline');
  expect(article.querySelector('#section-legacy-note').parentElement).toBe(article);
  expect(article.textContent.match(/Старая редакционная пометка\./g)).toHaveLength(1);
});

test('a timeline-only KVN team keeps old history anchors on chronology without a history section', async () => {
  await renderPilot({ _id: 'timeline-only', slug: 'timeline-only', title: 'Только хронология', modules: [
    { id: 'chronology', type: 'timeline', data: { events: [{ year: '2004', title: 'Дебют' }] } },
  ] }, {});

  const article = host.querySelector('#team-content');
  const timeline = article.querySelector('#timeline');
  expect(article.firstElementChild).toBe(timeline);
  expect(timeline.querySelector('#history')).not.toBeNull();
  expect(timeline.querySelector('#p4-team-history')).not.toBeNull();
  expect(article.querySelector('#history-title')).toBeNull();
  expect(host.querySelector('nav[aria-label="Оглавление"]')).toBeNull();
});

test('KVN teams keep all distinct roster subsections and anchors before one history section', async () => {
  await renderPilot({ _id: 'split-roster', slug: 'split-roster', title: 'Несколько составов', modules: [
    textModule('roster-primary', 'Состав команды', '<p>Первый участник.</p>'),
    textModule('history-early', 'История команды', '<p>Ранний период.</p>'),
    textModule('history-note', '', '<p>Продолжение раннего периода.</p>'),
    textModule('authors', 'Авторская группа', '<h3>Авторы команды:</h3><p>Второй участник.</p>'),
    textModule('after-authors', '', '<p>Пояснение к авторскому составу.</p>'),
    textModule('history-late', 'История команды: возвращение', '<p>Поздний период.</p>'),
  ] }, {
    roster_blocks: [{ module_id: 'roster-primary', complete: false }, { module_id: 'authors', complete: false }],
  });

  const article = host.querySelector('#team-content');
  expect([...article.querySelectorAll(':scope > [data-team-section]')].map(section => section.id)).toEqual([
    'roster', 'section-authors', 'history',
  ]);
  expect(article.querySelector('#section-roster-primary')).not.toBeNull();
  expect(article.querySelector('#section-authors').textContent).toContain('Второй участник.');
  const history = article.querySelector('#history');
  expect(history.querySelectorAll('h2')).toHaveLength(1);
  expect(history.querySelector('#section-history-early')).not.toBeNull();
  expect(history.querySelector('#section-history-late')).not.toBeNull();
  expect([...history.querySelectorAll('.hp-team-prose')].map(block => block.textContent)).toEqual([
    'Ранний период.', 'Продолжение раннего периода.', 'Поздний период.',
  ]);
  expect(history.textContent).not.toContain('Пояснение к авторскому составу.');
  expect(article.querySelector('#section-after-authors').parentElement).toBe(article);
  expect([...host.querySelectorAll('nav[aria-label="Оглавление"] a')].map(link => link.getAttribute('href'))).toEqual([
    '#roster', '#section-authors', '#history',
  ]);
});

test('P4 keeps same-year leagues separate and each season can open and close independently', async () => {
  publicApi.getTeamParticipations.mockResolvedValue({ data: { seasons: [
    {
      _id: 'premier-2015', season_year: 2015, season_path: 'kvn/pl-kvn/pl-2015',
      tournament: { title: 'Премьер-лига КВН', order: 2 }, best_stage_code: '1/4',
      games: [
        { _id: 'premier-quarter', game_id: 'quarter-id', game_name: '1/4 финала', place: 4, total: 9.4 },
        { _id: 'premier-eighth', game_id: 'eighth-id', game_name: 'Вторая 1/8 финала', place: 2, total: 12.6 },
      ],
    },
    {
      _id: 'main-2015', season_id: 'season-main-2015', season_year: 2015, season_path: 'kvn/vl-kvn/vl-2015',
      tournament: { title: 'Высшая лига КВН', order: 1 }, best_stage_code: 'final', name: 'Другое название',
      games: [{ _id: 'main-final', game_id: 'final / #', game_name: 'Финал', place: 2, total: 9.6 }],
    },
  ] } });
  await renderPilot({ _id: 'team', slug: 'soyuz', title: 'Союз', modules: [] }, {});

  const results = host.querySelector('#results');
  expect(results.querySelectorAll('h2')).toHaveLength(1);
  expect(results.querySelector('h2').textContent).toBe('Игры и сезоны');
  expect(host.querySelectorAll('.hp-team-season-results')).toHaveLength(0);
  const rows = [...results.querySelectorAll('.hp-team-season-row')];
  expect(rows).toHaveLength(2);
  expect(rows.map(row => row.querySelector('th').textContent)).toEqual(['2015', '2015']);
  expect(rows[0].textContent).toContain('Высшая лига КВН');
  expect(rows[0].textContent).toContain('Финалист');
  expect(rows[0].textContent).toContain('как «Другое название»');
  expect(rows[1].textContent).toContain('Премьер-лига КВН');
  expect(rows[1].textContent).toContain('1/4 финала');
  expect(document.getElementById('participation-season-season-main-2015')).toBe(rows[0]);
  expect(document.getElementById('participation-season-premier-2015')).toBe(rows[1]);
  expect(rows[0].hidden).toBe(false);
  expect(rows[1].hidden).toBe(false);
  const [main, premier] = rows.map(row => row.querySelector('button'));
  expect(main.getAttribute('aria-label')).toBe('1 игра за 2015 год, Высшая лига КВН');
  expect(premier.getAttribute('aria-label')).toBe('2 игры за 2015 год, Премьер-лига КВН');
  const mainPanel = document.getElementById(main.getAttribute('aria-controls'));
  const premierPanel = document.getElementById(premier.getAttribute('aria-controls'));
  expect(mainPanel).not.toBeNull();
  expect(premierPanel).not.toBeNull();
  expect(mainPanel).not.toBe(premierPanel);
  expect(mainPanel.hidden).toBe(true);
  expect(premierPanel.hidden).toBe(true);

  await act(async () => main.click());
  expect(main.getAttribute('aria-expanded')).toBe('true');
  expect(mainPanel.hidden).toBe(false);
  expect(premierPanel.hidden).toBe(true);
  await act(async () => premier.click());
  expect(mainPanel.hidden).toBe(false);
  expect(premierPanel.hidden).toBe(false);
  expect(mainPanel.querySelector('a').getAttribute('href')).toBe('/kvn/vl-kvn/vl-2015#game-final%20%2F%20%23');
  expect(mainPanel.textContent).toContain('2-е место · 9,6 б.');
  expect(premierPanel.textContent).toContain('1/4 финала');
  expect(premierPanel.textContent).toContain('Вторая 1/8 финала');
  expect(premierPanel.querySelector('a').getAttribute('href')).toBe('/kvn/pl-kvn/pl-2015#game-quarter-id');
  await act(async () => main.click());
  expect(main.getAttribute('aria-expanded')).toBe('false');
  expect(mainPanel.hidden).toBe(true);
  expect(premierPanel.hidden).toBe(false);
});

test('P4 places games and seasons after editorial content and keeps protocol-less seasons and old anchors', async () => {
  publicApi.getTeamParticipations.mockResolvedValue({ data: { seasons: [{
    _id: 'no-protocols', season_year: 2001, season_path: 'kvn/vl-kvn/vl-2001',
    tournament: { title: 'Высшая лига КВН' }, best_stage_name: 'Полуфиналы', games: [],
  }] } });
  await renderPilot({ _id: 'mgsu', slug: 'mgsu', title: 'МГСУ', modules: [
    textModule('manual-archive', 'Архив выступлений МГСУ', '<p>Редакционная история выступлений.</p>'),
    { id: 'manual-table', type: 'table', visible: true, data: {
      title: 'Игры и фестивали', headers: ['Год'], rows: [['2001']], hasHeaders: true,
    } },
  ] }, {});

  const results = host.querySelector('#results');
  expect(results).not.toBeNull();
  expect(results.querySelector('h2').textContent).toBe('Игры и сезоны');
  expect(results.textContent).toContain('Нет протоколов');
  expect(results.textContent).toContain('1/2 финала');
  expect(results.querySelector('button')).toBeNull();
  expect(results.querySelector('a[href="/kvn/vl-kvn/vl-2001"]')).not.toBeNull();
  expect(results.querySelector('#section-participations')).not.toBeNull();
  expect(results.querySelector('#season-results')).not.toBeNull();
  expect(host.querySelector('nav[aria-label="Оглавление"] a[href="#results"]').textContent).toBe('Игры и сезоны');
  const archive = host.querySelector('#section-manual-archive');
  expect(archive.textContent).toContain('Редакционная история выступлений.');
  expect(results.compareDocumentPosition(archive)).toBe(Node.DOCUMENT_POSITION_PRECEDING);
  const archiveTable = [...host.querySelectorAll('#team-content table')].find(table => !results.contains(table));
  expect(archiveTable.textContent).toContain('2001');
  expect(results.compareDocumentPosition(archiveTable)).toBe(Node.DOCUMENT_POSITION_PRECEDING);
  expect(results.nextElementSibling.classList.contains('hp-team-supplements')).toBe(true);
});

test('P4 show teams retain seasons and results in history without the KVN games block', async () => {
  publicApi.getTeamParticipations.mockResolvedValue({ data: { seasons: [{
    _id: 'show-season', season_year: 2025, season_path: 'shows/zvezdy-ntv/season-2',
    tournament: { title: 'Звёзды' }, is_champion: true,
    games: [{ _id: 'show-game', game_id: 'show-final', game_name: 'Финал' }],
  }] } });
  await renderPilot({ _id: 'show-team', show_id: 'show', slug: 'soyuz', title: 'Союз', modules: [] }, {});

  const history = host.querySelector('#history');
  expect(history.querySelector('#season-results').textContent).toBe('Сезоны и результаты');
  expect(history.querySelector('a[href="/shows/zvezdy-ntv/season-2"]').textContent).toBe('Звёзды');
  expect(history.textContent).toContain('Чемпион');
  expect(host.querySelector('#results')).toBeNull();
  expect(host.querySelector('.hp-team-games')).toBeNull();
});

test('P4 show team keeps a second seasonal roster, its editorial caption and a working portrait', async () => {
  await renderPilot({
    _id: 'show-team', show_id: 'show', slug: 'soyuz', title: 'Союз', modules: [
      textModule('roster', 'Состав команды', '<ul><li>Антон</li></ul>'),
      textModule('history', 'История команды', '<p>История команды шоу.</p>'),
      textModule('third-season', 'Состав команды', '<h3>Известные участники третьего сезона:</h3><ul><li><a href="/people/ivan">Иван Абрамов</a> — звезда (3 сезон, 2026)</li></ul>'),
    ],
  }, {
    total: 2, roster_blocks: [{ module_id: 'roster', complete: true }, { module_id: 'third-season', complete: true }],
    current: [
      { _id: 'member-one', person_name: 'Антон', source_ref: 'roster' },
      { _id: 'member-two', person_name: 'Иван Абрамов', source_ref: 'third-season', person: { slug: 'ivan', photo: '/media/ivan.jpg' } },
    ],
  });

  const toc = host.querySelector('nav[aria-label="Оглавление"]');
  expect([...toc.querySelectorAll('a')].map(a => a.textContent)).toEqual(['Состав команды', 'История команды', 'Известные участники третьего сезона']);
  expect(host.querySelector('#roster').textContent).not.toContain('Иван');
  const additionalRoster = host.querySelector('#section-third-season');
  expect(additionalRoster.querySelector('img').getAttribute('src')).toBe('/media/ivan.jpg');
  expect(additionalRoster.textContent).toContain('звезда (3 сезон, 2026)');
  expect(publicApi.getTeamProjects).not.toHaveBeenCalled();
});

test('show roster sections keep repeated people, portraits, years and a linked editorial note', async () => {
  await renderPilot({ _id: 'moscow', show_id: 'igra', title: 'Сборная Москвы', modules: [
    textModule('concerts', 'Состав в шоу «Концерты»', '<ul><li>Гар Дмитриев — капитан (2023–2024)</li></ul>'),
    textModule('teams', 'Состав в шоу «Команды»', '<ul><li>Гар Дмитриев — автор (с 2025)</li><li>Николай Михеев (команда КВН <a href="/kvn/teams/vizit">«ВиZиТ»</a>)</li></ul>'),
    textModule('history', 'История команды', '<p>История московской команды.</p>'),
  ] }, {
    total: 3, roster_blocks: [
      { module_id: 'concerts', complete: true, roster_section: 'concerts' },
      { module_id: 'teams', complete: false, roster_section: 'teams' },
    ],
    former: [{ _id: 'gar-concerts', source: 'roster_text', source_ref: 'concerts', roster_section: 'concerts', person_name: 'Гар Дмитриев',
      roles: ['капитан'], from_year: 2023, to_year: 2024, person: { slug: 'gar', photo: '/media/gar.jpg' } }],
    current: [
      { _id: 'gar-teams', source: 'manual', source_ref: 'teams', roster_section: 'teams', person_name: 'Гар Дмитриев',
        roles: ['автор'], from_year: 2025, person: { slug: 'gar', photo: '/media/gar.jpg' } },
      { _id: 'nikolay', source_ref: 'teams', roster_section: 'teams', person_name: 'Николай Михеев', note: 'команда КВН «ВиZиТ»' },
    ],
  });
  const concerts = host.querySelector('#roster');
  const teams = host.querySelector('#section-teams');
  expect(concerts.querySelectorAll('a[href="/people/gar"]')).toHaveLength(1);
  expect(concerts.textContent).toContain('2023–2024');
  expect(concerts.textContent).not.toContain('автор');
  expect(teams.querySelector('a[href="/people/gar"]')).not.toBeNull();
  expect(teams.querySelector('img').getAttribute('src')).toBe('/media/gar.jpg');
  expect(teams.textContent).toContain('с 2025');
  expect(teams.querySelector('a[href="/kvn/teams/vizit"]').textContent).toBe('«ВиZиТ»');
  expect(teams.textContent.match(/Николай Михеев/g)).toHaveLength(1);
  expect(teams.querySelectorAll('.team-roster-marker')[1].classList.contains('hp-team-member-marker')).toBe(true);
  expect([...host.querySelectorAll('#team-content > [data-team-section]')].map(section => section.id)).toEqual([
    'roster', 'section-teams', 'history',
  ]);
  expect([...host.querySelectorAll('nav[aria-label="Оглавление"] a')].map(link => link.getAttribute('href'))).toEqual([
    '#roster', '#section-teams', '#history',
  ]);
});

test('a complete secondary show roster renders its own structured roles and years', async () => {
  await renderPilot({ _id: 'moscow', show_id: 'igra', title: 'Сборная Москвы', modules: [
    textModule('concerts', 'Состав в шоу «Концерты»', '<ul><li>Гар Дмитриев</li></ul>'),
    textModule('teams', 'Состав в шоу «Команды»', '<ul><li>Гар Дмитриев</li></ul>'),
  ] }, {
    total: 2, roster_blocks: [
      { module_id: 'concerts', complete: true, roster_section: 'concerts' },
      { module_id: 'teams', complete: true, roster_section: 'teams' },
    ],
    current: [
      { _id: 'gar-concerts', source_ref: 'concerts', roster_section: 'concerts', person_name: 'Гар Дмитриев', roles: ['капитан'], from_year: 2023 },
      { _id: 'gar-teams', source_ref: 'teams', roster_section: 'teams', person_name: 'Гар Дмитриев', roles: ['автор'], from_year: 2025 },
    ],
  });
  const teams = host.querySelector('#section-teams');
  expect(teams.querySelectorAll('.hp-team-roster li')).toHaveLength(1);
  expect(teams.textContent).toContain('автор');
  expect(teams.textContent).toContain('2025');
  expect(teams.textContent).not.toContain('капитан');
  expect(teams.textContent).not.toContain('2023');
});


test('public profile groups achievements by person and result and marks unlinked roster names', async () => {
  publicApi.getTeamProjects.mockResolvedValue({ data: { items: [
    { show_id: 'first', show_title: 'Первый проект', show_url: '/shows/first', members: [
      { person_id: 'one', person_name: 'Первый участник', achievement: 'winner' },
    ] },
    { show_id: 'second', show_title: 'Второй проект', show_url: '/shows/second', members: [
      { person_id: 'one', person_name: 'Первый участник', achievement: 'participant' },
    ] },
  ] } });
  await renderPilot({ _id: 'team', slug: 'soyuz', title: 'Союз', modules: [
    textModule('roster', 'Состав команды', '<p>Известный игрок</p><p>Редакционное пояснение</p><p>Неизвестный игрок — гитара</p>'),
  ] }, {
    roster_blocks: [{ module_id: 'roster', complete: false }],
    current: [
      { _id: 'known', source_ref: 'roster', person_name: 'Известный игрок', person: { slug: 'known' } },
      { _id: 'unknown', source_ref: 'roster', person_name: 'Неизвестный игрок' },
    ],
  });
  const projects = host.querySelector('#projects');
  expect(projects.querySelectorAll('[data-project-person]')).toHaveLength(1);
  expect(projects.textContent.match(/Первый участник/g)).toHaveLength(1);
  expect(projects.querySelector('[data-project-role="Победитель"]').textContent).toContain('Первый проект');
  expect(projects.querySelector('[data-project-role="Участник"]').textContent).toContain('Второй проект');
  expect(projects.querySelector('a[href="/shows/first"]').textContent).toBe('Первый проект');
  const roster = host.querySelector('#roster');
  expect(roster.querySelectorAll('.team-roster-entry')).toHaveLength(2);
  expect(roster.querySelector('a[href="/people/known"]').textContent).toBe('Известный игрок');
  expect(roster.querySelectorAll('.team-roster-marker')[1].classList.contains('hp-team-member-marker')).toBe(true);
  expect(roster.textContent).toContain('Редакционное пояснение');
});
