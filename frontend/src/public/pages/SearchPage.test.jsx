import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import SearchPage from './SearchPage';
import publicApi from '../utils/api';
import { DesignPilotProvider } from '../design-p4/DesignPilot';

jest.mock('../utils/api', () => ({
  __esModule: true,
  default: {
    search: jest.fn(),
  },
}));

let host;
let root;

beforeEach(() => {
  jest.clearAllMocks();
  sessionStorage.clear();
  publicApi.search.mockResolvedValue({ data: {} });
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

test('requests the expanded result limit for the full search page', async () => {
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={['/search?q=%D0%93%D1%83']}>
        <SearchPage />
      </MemoryRouter>
    );
  });

  expect(publicApi.search).toHaveBeenCalledWith('Гу', { limit: 100, include_content_total: true });
});

test('filters by type and links a nested show by full_path', async () => {
  publicApi.search.mockResolvedValue({ data: {
    show: [{ _id: 's1', title: 'Сезон', slug: 'season-2', full_path: 'zvezdy-ntv/season-2' }],
  } });
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={['/search?q=%D0%97%D0%B2%D1%91%D0%B7%D0%B4%D1%8B&type=show']}>
        <SearchPage />
      </MemoryRouter>
    );
  });

  expect(publicApi.search).toHaveBeenCalledWith('Звёзды', { limit: 100, types: 'show' });
  expect(host.querySelector('a[href="/shows/zvezdy-ntv/season-2"]')).toBeTruthy();
  expect(host.querySelector('[aria-pressed="true"]')?.textContent).toBe('Шоу');
});

test('pilot reports failure and retries the same query with its selected type', async () => {
  publicApi.search.mockRejectedValueOnce(new Error('offline'));
  await act(async () => root.render(<MemoryRouter initialEntries={['/search?q=Союз&type=team&design=p4']}>
    <DesignPilotProvider><SearchPage /></DesignPilotProvider>
  </MemoryRouter>));
  const alert = host.querySelector('[role="alert"]');
  expect(alert.querySelector('h2')?.textContent).toBe('Не удалось выполнить поиск');
  expect(host.querySelector('input[type="search"]').value).toBe('Союз');
  await act(async () => alert.querySelector('button').click());
  expect(publicApi.search).toHaveBeenCalledTimes(2);
  expect(publicApi.search).toHaveBeenLastCalledWith('Союз', { limit: 100, types: 'team' });
  expect(host.querySelector('[role="alert"]')).toBeNull();
  expect(host.textContent).toContain('Попробуйте другое слово или проверьте написание.');
});

test('shows a page body match in All with the original destination and a content filter', async () => {
  publicApi.search.mockResolvedValue({ data: { article: [{
    _id: 'other', title: 'Статья', slug: 'other', search_rank: 1,
  }], content: [{
    _id: 'league', source_type: 'kvn', title: 'Высшая лига КВН', path: '/kvn/vl-kvn',
    search_excerpt: 'Была единственной официальной лигой.', search_rank: 0,
  }] } });
  await act(async () => root.render(<MemoryRouter initialEntries={['/search?q=единственной']}>
    <SearchPage />
  </MemoryRouter>));
  const result = host.querySelector('a[href="/kvn/vl-kvn"]');
  expect(host.querySelector('.hp-p4-search-results a')).toBe(result);
  expect(result.textContent).toContain('единственной официальной лигой');
  expect(result.textContent).toContain('Высшая лига КВН');
  expect(result.querySelector('small').textContent).toBe('Содержимое');
  const filters = [...host.querySelectorAll('nav button')];
  expect(filters.map(button => button.textContent)).toEqual(['Все', 'Люди', 'Команды', 'Шоу', 'Статьи', 'Новости', 'КВН', 'Содержимое']);
  await act(async () => filters.find(button => button.textContent === 'Содержимое').click());
  expect(publicApi.search).toHaveBeenLastCalledWith('единственной', {limit: 100, types: 'content', include_content_total: true});
  expect(host.querySelector('[aria-pressed="true"]').textContent).toBe('Содержимое');
});

test('opens the full search when following an old city filter bookmark', async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={['/search?q=Москва&type=city']}>
    <SearchPage />
  </MemoryRouter>));
  expect(publicApi.search).toHaveBeenLastCalledWith('Москва', {limit: 100, include_content_total: true});
  expect(host.querySelector('[aria-pressed="true"]').textContent).toBe('Все');
});

test('follows the remaining content matches from All and returns to the first page', async () => {
  const content = Array.from({length: 112}, (_, i) => ({
    _id: String(i), source_type: 'article', title: `Материал ${i + 1}`, path: `/articles/page-${i + 1}`,
  }));
  publicApi.search.mockImplementation(async (_q, params) => {
    const start = params.content_offset || 0;
    return {data: {content: content.slice(start, start + 100), content_total: content.length}};
  });
  await act(async () => root.render(<MemoryRouter initialEntries={['/search?q=Дорохов']}><SearchPage /></MemoryRouter>));
  expect(host.querySelector('.hp-p4-search-count strong').textContent).toBe('112');
  expect(host.querySelectorAll('.hp-p4-search-results li')).toHaveLength(100);
  const more = [...host.querySelectorAll('a')].find(link => link.textContent.includes('Ещё совпадения в содержимом'));
  await act(async () => more.click());
  expect(publicApi.search).toHaveBeenLastCalledWith('Дорохов', {
    limit: 100, include_content_total: true, types: 'content', content_offset: 100,
  });
  expect(host.querySelectorAll('.hp-p4-search-results li')).toHaveLength(12);
  expect(host.querySelector('.hp-p4-search-results a').getAttribute('href')).toBe('/articles/page-101');
  await act(async () => host.querySelector('button[aria-label="Предыдущая страница"]').click());
  expect(host.querySelector('.hp-p4-search-results a').getAttribute('href')).toBe('/articles/page-1');
});
