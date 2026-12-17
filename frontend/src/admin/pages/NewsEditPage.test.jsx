import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import NewsEditPage from './NewsEditPage';
import { contentApi } from '../utils/api';

jest.mock('../utils/api', () => ({ contentApi: { getNews: jest.fn(), updateNews: jest.fn(), createNews: jest.fn() }, getErrorMessage: (_error, fallback) => fallback }));
jest.mock('../components/TagSelector', () => () => null);
jest.mock('../components/PersonSelector', () => () => null);
jest.mock('../components/ModuleEditor', () => () => null);
jest.mock('../components/MediaSelector', () => () => null);
jest.mock('../components/RelatedArticlesSelector', () => () => null);
jest.mock('../components/ContentRelationSelector', () => () => null);

let host;
let root;
const source = { title: 'Публикация', url: 'https://example.org/article' };
const documentData = { _id: 'news', title: 'Старая новость', slug: 'old-news', status: 'published', content: '<p style="color:red">Исходный HTML</p>',
  modules: [{ id: 'legacy', type: 'text_block', data: { content: '<font color="red">Исходный модуль</font>' }, visible: true, imported: true }],
  created_at: '2020-01-01T00:00:00Z', published_at: '2021-01-01T00:00:00Z', updated_at: '2022-01-01T00:00:00Z', cover_image: null, sources: [source] };
const button = label => [...host.querySelectorAll('button')].find(node => node.textContent === label);
const input = async (selector, value) => act(async () => {
  const node = host.querySelector(selector);
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(node, value);
  node.dispatchEvent(new Event('input', { bubbles: true }));
});
const mount = () => act(async () => root.render(<MemoryRouter initialEntries={['/admin/news/news']}><Routes><Route path="/admin/news/:id" element={<NewsEditPage />} /></Routes></MemoryRouter>));
beforeEach(() => {
  contentApi.getNews.mockResolvedValue({ data: JSON.parse(JSON.stringify(documentData)) });
  contentApi.updateNews.mockResolvedValue({ data: { id: 'news', updated: true } });
  host = document.createElement('div'); document.body.appendChild(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); jest.clearAllMocks(); });

test('editing only sources sends a narrow patch and keeps the legacy text, modules and publication dates out of it', async () => {
  await mount();
  await input('#news-source-0-title', 'Официальная публикация');
  await input('#news-source-0-url', 'https://example.org/news?a=1&b=2');
  await act(async () => button('Сохранить').click());
  expect(contentApi.updateNews).toHaveBeenCalledWith('news', { sources: [{ title: 'Официальная публикация', url: 'https://example.org/news?a=1&b=2' }] });
  await act(async () => button('Сохранить').click());
  expect(contentApi.updateNews).toHaveBeenCalledTimes(1);
});

test('removing every source explicitly clears the list', async () => {
  await mount();
  await act(async () => host.querySelector('[aria-label="Удалить источник 1"]').click());
  await act(async () => button('Сохранить').click());
  expect(contentApi.updateNews).toHaveBeenCalledWith('news', { sources: [] });
});

test('adding a valid source preserves its exact URL and source order', async () => {
  await mount();
  await act(async () => button('Добавить источник').click());
  await input('#news-source-1-title', 'Второй источник');
  await input('#news-source-1-url', 'https://example.net');
  await act(async () => button('Сохранить').click());
  expect(contentApi.updateNews).toHaveBeenCalledWith('news', { sources: [source, { title: 'Второй источник', url: 'https://example.net' }] });
});

test('invalid or relative URLs are explained before saving', async () => {
  await mount();
  await input('#news-source-0-url', 'https:///example.org');
  await act(async () => button('Сохранить').click());
  expect(contentApi.updateNews).not.toHaveBeenCalled();
  expect(host.textContent).toContain('корректную абсолютную HTTP(S)-ссылку');
  expect(document.activeElement).toBe(host.querySelector('#news-source-0-url'));
});

test('opening an old publication without sources does not send a fabricated cover or rewrite content', async () => {
  const old = { ...documentData }; delete old.sources;
  contentApi.getNews.mockResolvedValue({ data: old });
  await mount();
  await act(async () => button('Сохранить').click());
  expect(contentApi.updateNews).not.toHaveBeenCalled();
  await act(async () => button('Добавить источник').click());
  await input('#news-source-0-title', 'Официальный сайт');
  await input('#news-source-0-url', 'https://example.org');
  await act(async () => button('Сохранить').click());
  expect(contentApi.updateNews).toHaveBeenCalledWith('news', { sources: [{ title: 'Официальный сайт', url: 'https://example.org' }] });
});
