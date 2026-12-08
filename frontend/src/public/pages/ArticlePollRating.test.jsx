import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import ArticleDetailPage from './ArticleDetailPage';
import { DesignPilotFrame, DesignPilotProvider } from '../design-p4/DesignPilot';
import { publicApi } from '../utils/api';

jest.mock('date-fns/locale', () => ({ ru: {} }));
jest.mock('../utils/api', () => {
  const publicApi = { getArticle: jest.fn(), getPoll: jest.fn() };
  return { __esModule: true, publicApi, default: publicApi };
});
jest.mock('../components/RatingCard', () => () => <div aria-label="Рейтинг статьи" />);
jest.mock('../components/RelatedArticles', () => () => null);

const poll = { type: 'poll', id: 'poll-module', order: 1, data: { poll_id: 'poll' } };
const text = { type: 'text_block', id: 'text-module', order: 2, data: { content: '<p>Самостоятельный текст статьи.</p>' } };
let host;
let root;

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  publicApi.getPoll.mockResolvedValue({ data: {
    id: 'poll', question: 'Вопрос опроса?', archive_mode: true, results_visible: true, options: [], total_votes: 0,
  } });
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

async function mount(article, design = 'p4') {
  publicApi.getArticle.mockResolvedValue({ data: { _id: 'article', slug: 'example', title: 'Пример', ...article } });
  await act(async () => root.render(<MemoryRouter initialEntries={[`/articles/example?design=${design}`]}>
    <DesignPilotProvider><DesignPilotFrame><Routes>
      <Route path="/articles/:slug" element={<ArticleDetailPage />} />
    </Routes></DesignPilotFrame></DesignPilotProvider>
  </MemoryRouter>));
}

test('a standalone poll with only a cover, a separator, and hidden text has no article rating', async () => {
  await mount({ modules: [
    { id: 'cover', type: 'image', order: 0, data: { url: '/media/cover.jpg' } }, poll,
    { ...text, visible: false }, { id: 'divider', type: 'divider', order: 3 },
  ] });
  expect(host.textContent).toContain('Вопрос опроса?');
  expect(host.querySelector('.hp-editorial-page')).not.toBeNull();
  expect(host.querySelector('[aria-label="Рейтинг статьи"]')).toBeNull();
});

test('a migrated poll page retains no rating in classic when it has a supplemental text block', async () => {
  await mount({ old_urls: ['/oprosy/example.html'], modules: [poll, text] }, 'classic');
  expect(host.textContent).toContain('Самостоятельный текст статьи.');
  expect(host.querySelector('[aria-label="Рейтинг статьи"]')).toBeNull();
});

test('a regular article with an embedded poll still displays its article rating', async () => {
  await mount({ modules: [poll, text] });
  expect(host.querySelector('.hp-editorial-page')).not.toBeNull();
  expect(host.textContent).toContain('Вопрос опроса?');
  expect(host.querySelector('[aria-label="Рейтинг статьи"]')).not.toBeNull();
});

test('P4 keeps source headings, anchored tables and author metadata for an ordinary article', async () => {
  await mount({ author_name: 'Автор статьи', content: '<h2 id="history">История</h2><table><tr><td>Материал архива</td></tr></table>' });
  expect(host.querySelector('.hp-editorial-page h1').textContent).toBe('Пример');
  expect(host.querySelector('#history').textContent).toBe('История');
  expect(host.querySelector('[role="region"][tabindex="0"] table').textContent).toBe('Материал архива');
  expect(host.textContent).toContain('Автор статьи');
});

test('P4 builds an article contents from existing module titles and HTML headings in reading order', async () => {
  await mount({ modules: [
    { type: 'text_block', order: 2, data: { content: '<h2 id="legacy-heading">Итоги</h2><h3>Подробности</h3>' } },
    { type: 'text_block', order: 1, data: { title: 'Предыстория', anchor_id: 'old-intro', content: '<p>Текст статьи</p>' } },
  ] });
  const links = [...host.querySelectorAll('nav[aria-label="Оглавление"] a')];
  expect(links.map(a => a.textContent)).toEqual(['Предыстория', 'Итоги', 'Подробности']);
  expect(links.slice(0, 2).map(a => a.getAttribute('href'))).toEqual(['#old-intro', '#legacy-heading']);
  expect(document.getElementById(links[2].getAttribute('href').slice(1)).textContent).toBe('Подробности');
});

test('hidden article modules do not restore the previous legacy body', async () => {
  await mount({ content: '<p>Предыдущая редакция</p>', modules: [
    { ...text, visible: false, data: { content: '<p>Снятый с публикации раздел</p>' } },
  ] });
  expect(host.querySelector('h1').textContent).toBe('Пример');
  expect(host.textContent).not.toContain('Предыдущая редакция');
  expect(host.textContent).not.toContain('Снятый с публикации раздел');
});

test('an article with only a cover retains its legacy body', async () => {
  await mount({ content: '<p>Текст архивной статьи</p>', modules: [
    { id: 'cover', type: 'image', order: 0, data: { url: '/media/cover.jpg' } },
  ] });
  expect(host.textContent).toContain('Текст архивной статьи');
  expect(host.querySelector('.hp-editorial-cover img').getAttribute('src')).toBe('/media/cover.jpg');
});

test.each([true, false])('a cover and hidden body do not revive legacy text (cover ID: %s)', async hasId => {
  await mount({ content: '<p>Предыдущая редакция</p>', modules: [
    { ...text, visible: false, order: -1, data: { content: '<p>Снятый с публикации раздел</p>' } },
    { ...(hasId ? { id: 'cover' } : {}), type: 'image', order: 0, data: { url: '/media/cover.jpg' } },
  ] });
  expect(host.querySelector('.hp-editorial-cover img').getAttribute('src')).toBe('/media/cover.jpg');
  expect(host.textContent).not.toContain('Предыдущая редакция');
  expect(host.textContent).not.toContain('Снятый с публикации раздел');
});
