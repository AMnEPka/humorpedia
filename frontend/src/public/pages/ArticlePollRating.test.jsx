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
  expect(host.querySelector('[aria-label="Рейтинг статьи"]')).toBeNull();
});

test('a migrated poll page retains no rating in classic when it has a supplemental text block', async () => {
  await mount({ old_urls: ['/oprosy/example.html'], modules: [poll, text] }, 'classic');
  expect(host.textContent).toContain('Самостоятельный текст статьи.');
  expect(host.querySelector('[aria-label="Рейтинг статьи"]')).toBeNull();
});

test('a regular article with an embedded poll still displays its article rating', async () => {
  await mount({ modules: [poll, text] });
  expect(host.textContent).toContain('Вопрос опроса?');
  expect(host.querySelector('[aria-label="Рейтинг статьи"]')).not.toBeNull();
});
