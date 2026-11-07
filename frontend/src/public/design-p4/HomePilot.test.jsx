import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import HomePage from '../pages/HomePage';
import publicApi from '../utils/api';
import { DesignPilotProvider } from './DesignPilot';

jest.mock('../utils/api', () => ({ __esModule: true, default: {
  getNews: jest.fn(), getPopularArticles: jest.fn(), getArticles: jest.fn(),
  getRandomArticle: jest.fn(), getRandomContent: jest.fn(),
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
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); jest.clearAllMocks(); });

test('pilot opening mixes dated latest articles and news, with real destination links', async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={['/?design=p4']}><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
  const feed = host.querySelector('[aria-labelledby="p4-home-news"]');
  expect(publicApi.getArticles).toHaveBeenCalledWith({ limit: 6, sort: '-published_at' });
  expect(feed.querySelector('a[href="/articles/fresh-article"]')?.textContent).toContain('СтатьяСвежая статья');
  expect(feed.querySelector('a[href="/news/fresh-news"]')?.textContent).toContain('НовостьСвежая новость');
  expect(feed.querySelector('time')?.dateTime).toBe('2026-11-02T10:00:00Z');
  expect(host.querySelector('a[href="/quizzes/quiz-random"]')).not.toBeNull();
  expect(host.querySelector('a[href="/people/person-random"]')).not.toBeNull();
});

test('classic home retains popular articles and does not request pilot-only feeds', async () => {
  await act(async () => root.render(<MemoryRouter><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
  expect(host.textContent).toContain('Популярные статьи');
  expect(host.querySelector('a[href="/articles/popular"]')).not.toBeNull();
  expect(publicApi.getArticles).not.toHaveBeenCalled();
  expect(publicApi.getRandomContent).not.toHaveBeenCalled();
});
