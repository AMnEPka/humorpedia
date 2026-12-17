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
