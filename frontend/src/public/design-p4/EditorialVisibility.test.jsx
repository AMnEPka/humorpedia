import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import EditorialPage from './EditorialPage';
import { DesignPilotFrame, DesignPilotProvider } from './DesignPilot';
import { EDITORIAL_SLUGS } from './editorialContent';
import { publicApi } from '../utils/api';

jest.mock('../components/RatingCard', () => () => null);
jest.mock('../components/RelatedArticles', () => () => null);
jest.mock('../utils/api', () => ({ publicApi: {
  getArticle: jest.fn(),
  getNewsItem: jest.fn(),
  getNews: jest.fn(),
} }));

let host;
let root;
beforeEach(() => {
  publicApi.getArticle.mockResolvedValue({ data: { title: 'Связанный материал' } });
  publicApi.getNewsItem.mockResolvedValue({ data: { title: 'Связанный материал' } });
  publicApi.getNews.mockResolvedValue({ data: { items: [] } });
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});
afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

async function mount(kind, material) {
  await act(async () => root.render(<MemoryRouter>
    <DesignPilotProvider><DesignPilotFrame>
      <EditorialPage kind={kind} material={material} modules={[]} />
    </DesignPilotFrame></DesignPilotProvider>
  </MemoryRouter>));
}

test.each(['article', 'news'])('%s keeps hidden content out of ordinary and curated layouts', async kind => {
  for (const slug of ['ordinary-material', EDITORIAL_SLUGS[kind]]) {
    await mount(kind, { title: 'Публикация', slug, content: '<p>Предыдущая редакция</p>',
      modules: [{ id: 'withdrawn', type: 'text_block', visible: false,
        data: { content: '<p>Снятый с публикации раздел</p>' } }] });
    expect(host.textContent).not.toContain('Предыдущая редакция');
    expect(host.textContent).not.toContain('Снятый с публикации раздел');
    expect(host.querySelector('h1').textContent).toBe('Публикация');
  }
});

test.each(['article', 'news'])('%s retains legacy text when no modules were configured', async kind => {
  await mount(kind, { title: 'Архивная публикация', slug: 'legacy', modules: [], content: '<p>Текст архива</p>' });
  expect(host.textContent).toContain('Текст архива');
});

test('news sources follow the text and articles do not render the news-only field', async () => {
  const material = { _id: 'news-source', title: 'Новость с источником', slug: 'news-source', content: '<p>Основной текст</p>', modules: [], sources: [{ title: 'Официальная публикация', url: 'https://example.org' }] };
  await mount('news', material);
  const sources = host.querySelector('.hp-news-sources');
  const prose = host.querySelector('#material-content');
  expect(sources).not.toBeNull();
  expect(prose.compareDocumentPosition(sources) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(sources.closest('.hp-editorial-reading')).not.toBeNull();
  await mount('article', material);
  expect(host.querySelector('.hp-news-sources')).toBeNull();
});

test('мобильные представления таблиц ограничены опубликованными статьями', async () => {
  const table = '<table><thead><tr><th>Команда</th><th>А</th><th>Б</th><th>Итого</th></tr></thead>'
    + '<tbody><tr><td>Первая</td><td>6</td><td>5</td><td>11</td></tr></tbody></table>';
  for (const [kind, status, enabled] of [['article', 'published', true], ['article', 'draft', false], ['news', 'published', false]]) {
    await mount(kind, { title: 'Таблица', slug: 'table-scope', status, content: table, modules: [] });
    expect(Boolean(host.querySelector('.hp-article-tables'))).toBe(enabled);
    expect(Boolean(host.querySelector('.hp-article-table-controls'))).toBe(enabled);
    expect(host.querySelector('table')).not.toBeNull();
  }
});

test('повтор анонса скрыт, полный абзац и переход к итогам доступны только в новости', async () => {
  const doc = { title: 'Анонс', slug: 'game', excerpt: 'Состав игры', hide_duplicate_excerpt: true,
    content: '<p>Состав игры и <a href="/people/host">ведущий</a>.</p>', modules: [],
    result_link: { href: '/kvn/vl-kvn/vl-2025', title: 'Результаты игры' } };
  await mount('news', doc);
  expect(host.querySelector('.hp-editorial-lead')).toBeNull();
  expect(host.querySelector('a[href="/people/host"]')).not.toBeNull();
  expect(host.querySelector('a.hp-news-outcome').getAttribute('href')).toBe(doc.result_link.href);
  await mount('article', doc);
  expect(host.querySelector('.hp-editorial-lead').textContent).toBe(doc.excerpt);
  expect(host.querySelector('.hp-news-outcome')).toBeNull();
});
