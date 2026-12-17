import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import NewsCard from './NewsCard';

jest.mock('date-fns/locale', () => ({ ru: {} }));

let host;
let root;

beforeEach(() => {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

test.each([[false, false], [false, true], [true, false], [true, true]])(
  'news card compact=%s marks only important=%s in its visible heading', async (compact, important) => {
    await act(async () => root.render(<MemoryRouter><NewsCard compact={compact} news={{
      slug: 'example', title: 'Новость', important, cover_image: '/media/news.jpg',
    }} /></MemoryRouter>));
    const mark = host.querySelector('h3 [aria-label="Важная новость"]');
    expect(Boolean(mark)).toBe(important);
    expect(host.querySelector('h3').textContent).toBe(important ? '🔥\u00a0Новость' : 'Новость');
    expect(host.querySelectorAll('[aria-label="Важная новость"]')).toHaveLength(important ? 1 : 0);
    if (!compact) expect(host.querySelector('img').alt).toBe('Новость');
  },
);
