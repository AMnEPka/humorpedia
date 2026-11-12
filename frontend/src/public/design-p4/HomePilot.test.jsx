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
  expect(publicApi.getNews).toHaveBeenCalledWith({ limit: 12, sort: '-published_at' });
  expect(publicApi.getArticles).toHaveBeenCalledWith({ limit: 6, sort: '-published_at' });
  expect(articles.querySelector('a[href="/articles/fresh-article"]')?.textContent).toContain('Свежая статья');
  expect(news.querySelector('a[href="/news/fresh-news"]')?.textContent).toContain('Свежая новость');
  expect(news.querySelector('time')?.dateTime).toBe('2026-11-01T10:00:00Z');
  expect(random.querySelector('a[href="/kvn/teams/real-team"]')).not.toBeNull();
  expect(random.querySelector('a[href="/shows/show-random"]')).not.toBeNull();
  expect(random.querySelector('a[href="/quizzes/quiz-random"]')).not.toBeNull();
  expect(random.querySelector('a[href="/people/person-random"] img')?.getAttribute('src')).toBe('/images/person.jpg');
});

test('classic home retains popular articles and does not request pilot-only feeds', async () => {
  await act(async () => root.render(<MemoryRouter><DesignPilotProvider><HomePage /></DesignPilotProvider></MemoryRouter>));
  expect(host.textContent).toContain('Популярные статьи');
  expect(host.querySelector('a[href="/articles/popular"]')).not.toBeNull();
  expect(publicApi.getArticles).not.toHaveBeenCalled();
  expect(publicApi.getRandomContent).not.toHaveBeenCalled();
  expect(publicApi.getTeamsByCategory).not.toHaveBeenCalled();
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
