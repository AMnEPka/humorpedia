import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import HomePage from '../pages/HomePage';
import publicApi from '../utils/api';
import { DesignPilotProvider } from './DesignPilot';

jest.mock('../utils/api', () => ({ __esModule: true, default: {
  getNews: jest.fn(), getPopularArticles: jest.fn(), getArticles: jest.fn(),
  getRandomArticle: jest.fn(), getRandomContent: jest.fn(),
  getTeamsByCategory: jest.fn(), getPerson: jest.fn(), getShowByPath: jest.fn(), getQuiz: jest.fn(),
  getHomePoll: jest.fn(), voteHomePoll: jest.fn(), cancelHomePollVote: jest.fn(),
} }));
jest.mock('date-fns', () => ({ formatDistanceToNow: () => 'недавно' }));
jest.mock('date-fns/locale', () => ({ ru: {} }));

let host;
let root;
beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
  publicApi.getNews.mockResolvedValue({ data: { items: [{ id: 'news', slug: 'fresh-news', title: 'Свежая новость', published_at: '2026-11-01T10:00:00Z' }] } });
  publicApi.getPopularArticles.mockResolvedValue({ data: { items: [{ id: 'popular', slug: 'popular', title: 'Популярная статья' }] } });
  publicApi.getArticles.mockResolvedValue({ data: { items: [{ id: 'article', slug: 'fresh-article', title: 'Свежая статья', published_at: '2026-11-02T10:00:00Z' }] } });
  publicApi.getRandomArticle.mockResolvedValue({ data: { slug: 'random', title: 'Случайная статья' } });
  publicApi.getRandomContent.mockImplementation(type => Promise.resolve({ data: { slug: `${type}-random`, title: `Случайный ${type}` } }));
  publicApi.getTeamsByCategory.mockResolvedValue({ data: { total: 1, items: [{ slug: 'real-team', title: 'Команда' }] } });
  publicApi.getPerson.mockResolvedValue({ data: { photo: { url: '/images/person.jpg' } } });
  publicApi.getShowByPath.mockResolvedValue({ data: {} });
  publicApi.getQuiz.mockResolvedValue({ data: {} });
  publicApi.getHomePoll.mockResolvedValue({ data: null });
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); jest.clearAllMocks(); });

test('pilot opening shows separate news and article feeds and links to real random items', async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={['/?design=p4']}><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
  const news = host.querySelector('[aria-labelledby="p4-home-news"]');
  const articles = host.querySelector('[aria-labelledby="p4-home-articles"]');
  const random = host.querySelector('[aria-labelledby="p4-home-random"]');
  expect(publicApi.getNews).toHaveBeenCalledWith({ limit: 12, sort: '-published_at', status: 'published' });
  expect(publicApi.getArticles).toHaveBeenCalledWith({ limit: 6, sort: '-published_at', status: 'published' });
  expect(articles.querySelector('a[href="/articles/fresh-article"]')?.textContent).toContain('Свежая статья');
  expect(news.querySelector('a[href="/news/fresh-news"]')?.textContent).toContain('Свежая новость');
  expect(news.querySelector('time')?.dateTime).toBe('2026-11-01T10:00:00Z');
  expect(random.querySelector('a[href="/kvn/teams/real-team"]')).not.toBeNull();
  expect(random.querySelector('a[href="/shows/show-random"]')).not.toBeNull();
  expect(random.querySelector('a[href="/quizzes/quiz-random"]')).not.toBeNull();
  expect(random.querySelector('a[href="/people/person-random"] img')?.getAttribute('src')).toBe('/images/person.jpg');
  expect(publicApi.getHomePoll).toHaveBeenCalledTimes(1);
  expect(random.querySelector('[data-poll-id]')).toBeNull();
});

test('bare home uses the complete public design and its feeds', async () => {
  await act(async () => root.render(<MemoryRouter><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
  expect(host.querySelector('a[href="/articles/fresh-article"]')).not.toBeNull();
  expect(publicApi.getArticles).toHaveBeenCalled();
  expect(publicApi.getRandomContent).toHaveBeenCalled();
  expect(publicApi.getTeamsByCategory).toHaveBeenCalled();
  expect(publicApi.getHomePoll).toHaveBeenCalled();
});

test('an unmeasurable home keeps the ten initial auto news rows', async () => {
  const previousMatchMedia = window.matchMedia;
  window.matchMedia = jest.fn(() => ({ matches: true }));
  host.hidden = true;
  publicApi.getNews.mockResolvedValue({ data: { items: Array.from({ length: 12 }, (_, index) => ({
    id: `news-${index}`, slug: `news-${index}`, title: `Новость ${index}`,
    published_at: '2026-11-01T10:00:00Z',
  })) } });
  try {
    await act(async () => root.render(<MemoryRouter><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
    const rows = [...host.querySelectorAll('.hp-p4-news-list li')];
    expect(rows).toHaveLength(12);
    expect(rows.map(row => row.hidden)).toEqual([...Array(10).fill(false), true, true]);
  } finally {
    window.matchMedia = previousMatchMedia;
  }
});

test.each([
  ['news only', false, [], 'auto'],
  ['empty articles', true, [], 'auto'],
  ['manual news', true, [{ slug: 'article', title: 'Статья' }], 'manual'],
])('%s retains all news rows without an automatic article fit', async (_name, enabled, articles, mode) => {
  const fallback = document.createElement('div');
  fallback.id = 'html-pilot-fallback';
  fallback.dataset.path = '/';
  const data = document.createElement('script');
  data.id = 'hp-home-data';
  data.type = 'application/json';
  data.textContent = JSON.stringify({
    settings: { title: 'Главная', links: [], random_enabled: false, cards: [],
      news: { enabled: true, mode, title: 'Новости' },
      articles: { enabled, mode: 'auto', title: 'Статьи' } },
    news: Array.from({ length: 12 }, (_, index) => ({ slug: `news-${index}`, title: `Новость ${index}` })),
    articles, random: [], poll: null,
  });
  fallback.appendChild(data);
  document.body.appendChild(fallback);
  try {
    await act(async () => root.render(<MemoryRouter><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
    const rows = [...host.querySelectorAll('.hp-p4-news-list li')];
    expect(rows).toHaveLength(12);
    expect(rows.every(row => !row.hidden)).toBe(true);
  } finally {
    fallback.remove();
  }
});

test('the server home snapshot supplies the first React frame while public feeds are unavailable', async () => {
  window.__HTML_PILOT__ = true;
  host.id = 'root';
  host.hidden = true;
  document.title = 'Серверные метаданные';
  const previousFetch = global.fetch;
  global.fetch = jest.fn();
  const fallback = document.createElement('div');
  fallback.id = 'html-pilot-fallback';
  fallback.dataset.path = '/';
  const data = document.createElement('script');
  data.id = 'hp-home-data';
  data.type = 'application/json';
  data.textContent = JSON.stringify({
    settings: { title: 'Серверная главная', links: [], random_enabled: false, cards: [],
      news: { enabled: true, mode: 'manual', title: 'Новости', more_label: 'Все новости' },
      articles: { enabled: true, mode: 'manual', title: 'Статьи', more_label: 'Все статьи' } },
    news: [{ slug: 'server-news', title: 'Серверная новость', published_at: '2026-12-08T10:00:00Z' }],
    articles: [{ slug: 'server-cover', title: 'Серверная статья', cover_image: '/images/server.jpg' }],
    random: [], poll: null,
  });
  fallback.appendChild(data);
  document.body.appendChild(fallback);
  publicApi.getNews.mockImplementation(() => new Promise(() => {}));
  publicApi.getArticles.mockImplementation(() => new Promise(() => {}));
  try {
    await act(async () => root.render(<MemoryRouter><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
    expect(host.querySelector('.hp-p4-home')).not.toBeNull();
    expect(host.querySelector('a[href="/news/server-news"]')).not.toBeNull();
    expect(host.querySelector('a[href="/articles/server-cover"] img')?.getAttribute('src')).toBe('/images/server.jpg');
    expect(publicApi.getNews).not.toHaveBeenCalled();
    expect(publicApi.getArticles).not.toHaveBeenCalled();
    expect(global.fetch).not.toHaveBeenCalled();
    expect(host.hidden).toBe(false);
    expect(document.title).toBe('Серверные метаданные');
    expect(document.getElementById('html-pilot-fallback')).toBeNull();
  } finally {
    fallback.remove();
    global.fetch = previousFetch;
    delete window.__HTML_PILOT__;
  }
});

test('the anonymous server poll is disabled until the browser vote is restored', async () => {
  const poll = { id: 'poll', question: 'Вопрос?', status: 'published', can_vote: true,
    results_visible: false, options: [{ id: 'a', text: 'КВН' }, { id: 'b', text: 'Стендап' }] };
  const fallback = document.createElement('div');
  fallback.id = 'html-pilot-fallback';
  fallback.dataset.path = '/';
  const data = document.createElement('script');
  data.id = 'hp-home-data';
  data.type = 'application/json';
  data.textContent = JSON.stringify({
    settings: { title: 'Главная', links: [], random_enabled: true, random_title: 'Наугад',
      cards: [{ kind: 'poll', enabled: true }], news: { enabled: false }, articles: { enabled: false } },
    news: [], articles: [], random: [], poll,
  });
  fallback.appendChild(data);
  document.body.appendChild(fallback);
  let restoreVote;
  publicApi.getHomePoll.mockImplementationOnce(() => new Promise(resolve => { restoreVote = resolve; }));
  try {
    await act(async () => root.render(<MemoryRouter><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
    expect(host.querySelector('.hp-home-poll-choice')?.getAttribute('aria-disabled')).toBe('true');
    expect(publicApi.getRandomContent).not.toHaveBeenCalled();
    await act(async () => restoreVote({ data: { ...poll, can_vote: false, selected_option_id: 'b', results_visible: true } }));
    expect(host.querySelector('[data-selected="true"]')?.textContent).toContain('Стендап');
    expect(host.querySelector('[aria-label="Отменить голос"]')).not.toBeNull();
  } finally {
    fallback.remove();
  }
});

test('pilot sends one immediate vote, waits for the server, and restores the same choice after cancellation', async () => {
  const open = {
    id: 'poll', question: 'Что вы смотрите?', status: 'published', options: [
      { id: 'a', text: 'КВН', percent: 80 },
      { id: 'b', text: 'Стендап', percent: 20 },
    ], can_vote: true, archive_mode: false, results_visible: true, selected_option_id: null,
  };
  publicApi.getHomePoll.mockResolvedValue({ data: open });
  let resolveVote;
  publicApi.voteHomePoll.mockImplementationOnce(() => new Promise(resolve => { resolveVote = resolve; }));
  publicApi.cancelHomePollVote
    .mockRejectedValueOnce({ response: { status: 503 } })
    .mockResolvedValueOnce({ data: open });
  await act(async () => root.render(<MemoryRouter initialEntries={['/?design=p4']}><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
  const card = host.querySelector('[data-poll-id="poll"]');
  const row = card.closest('.hp-p4-home-random');
  const quizCover = row.querySelector('.hp-p4-home-card--quiz img');
  const answers = card.querySelectorAll('button.hp-home-poll-choice');
  const results = () => card.querySelectorAll('.hp-home-poll-result:not([aria-hidden="true"])');
  expect(row.children).toHaveLength(5);
  expect(results()).toHaveLength(0);
  expect(card.querySelector('.hp-home-poll-fill')).toBeNull();
  expect(card.querySelector('[aria-label="Отменить голос"]')).toBeNull();

  await act(async () => {
    answers[1].focus();
    answers[1].click();
    answers[0].click();
  });
  expect(publicApi.voteHomePoll).toHaveBeenCalledTimes(1);
  expect(publicApi.voteHomePoll).toHaveBeenCalledWith('poll', 'b');
  expect(card.getAttribute('aria-busy')).toBe('true');
  expect(results()).toHaveLength(0);

  await act(async () => resolveVote({ data: { ...open, can_vote: false, selected_option_id: 'b' } }));
  const cancel = card.querySelector('[aria-label="Отменить голос"]');
  expect(document.activeElement).toBe(cancel);
  expect([...results()].map(item => item.textContent)).toEqual(['КВН80%', 'Стендап · ваш ответ20%']);
  expect(results()[1].getAttribute('data-selected')).toBe('true');

  await act(async () => cancel.click());
  expect(card.querySelector('[role="alert"]')?.textContent).toBe('Отмена не удалась.');
  expect(document.activeElement).toBe(cancel);
  expect(results()).toHaveLength(2);

  await act(async () => cancel.click());
  expect(publicApi.cancelHomePollVote).toHaveBeenCalledWith('poll');
  expect(results()).toHaveLength(0);
  expect(document.activeElement).toBe(card.querySelector('.hp-home-poll-choice[value="b"]'));
  expect(row.querySelector('.hp-p4-home-card--quiz img')).toBe(quizCover);
});

test('a refreshed anonymous session after unauthorized cancellation does not confirm the old vote was removed', async () => {
  const open = {
    id: 'poll', question: 'Что вы смотрите?', status: 'published',
    options: [{ id: 'a', text: 'КВН', percent: 60 }, { id: 'b', text: 'Стендап', percent: 40 }],
    selected_option_id: null, can_vote: true, results_visible: false,
  };
  publicApi.getHomePoll
    .mockResolvedValueOnce({ data: { ...open, selected_option_id: 'b', can_vote: false, results_visible: true } })
    .mockResolvedValueOnce({ data: open });
  publicApi.cancelHomePollVote.mockRejectedValueOnce({ response: { status: 401 } });
  await act(async () => root.render(<MemoryRouter initialEntries={['/?design=p4']}><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
  const card = host.querySelector('[data-poll-id="poll"]');
  await act(async () => card.querySelector('[aria-label="Отменить голос"]').click());
  expect(publicApi.getHomePoll).toHaveBeenCalledTimes(2);
  expect(publicApi.cancelHomePollVote).toHaveBeenCalledTimes(1);
  expect(card.querySelector('[role="status"]').textContent).toBe('');
  expect(card.querySelector('[role="alert"]').textContent).toBe('Отмена не удалась.');
  expect(card.querySelectorAll('.hp-home-poll-choice')).toHaveLength(2);
  expect(card.querySelector('.hp-home-poll-result')).toBeNull();
});

test('pilot selects the freshest four articles with real covers when available', async () => {
  publicApi.getArticles.mockResolvedValue({ data: { items: [
    { slug: 'first', title: 'Первая', cover_image: '/images/first.jpg' },
    { slug: 'placeholder', title: 'Заглушка', cover_image: '/media/imported/images/pattern/1.jpg' },
    { slug: 'second', title: 'Вторая', cover_image: { url: '/images/second.jpg' } },
    { slug: 'third', title: 'Третья', image: '/images/third.jpg' },
    { slug: 'fourth', title: 'Четвёртая', poster: '/images/fourth.jpg' },
  ] } });
  await act(async () => root.render(<MemoryRouter initialEntries={['/?design=p4']}><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
  const articles = host.querySelector('[aria-labelledby="p4-home-articles"]');
  expect([...articles.querySelectorAll('h3')].map(heading => heading.textContent)).toEqual(['Первая', 'Вторая', 'Третья', 'Четвёртая']);
});
