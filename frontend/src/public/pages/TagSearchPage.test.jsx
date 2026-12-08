import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import TagSearchPage from './TagSearchPage';
import publicApi from '../utils/api';

jest.mock('../utils/api', () => ({ __esModule: true, default: { searchByTag: jest.fn() } }));

test('opens an encoded tag, links all content types, and pages through the largest group', async () => {
  const tag = 'КВН / Ё? #1 %2F';
  publicApi.searchByTag.mockResolvedValue({ data: { total: 23, results: {
    city: { count: 1, items: [{ _id: 'c', name: 'Москва', slug: 'moscow' }] },
    show: { count: 1, items: [{ _id: 's', title: 'Сезон', slug: 'season', full_path: 'show/season' }] },
    kvn: { count: 21, items: [{ _id: 'k', title: 'Лига', full_path: 'kvn/vl-kvn' }] },
  } } });
  const host = document.createElement('div');
  const root = createRoot(host);
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={[`/tags/${encodeURIComponent(tag)}`]}>
      <Routes><Route path="/tags/:tag" element={<TagSearchPage />} /></Routes>
    </MemoryRouter>));
    expect(publicApi.searchByTag).toHaveBeenCalledWith(tag, { skip: 0, limit: 20 });
    for (const path of ['/city/moscow', '/shows/show/season', '/kvn/vl-kvn']) {
      expect(host.querySelector(`a[href="${path}"]`)).toBeTruthy();
    }
    await act(async () => host.querySelector('[aria-label="Следующая страница"]').click());
    expect(publicApi.searchByTag).toHaveBeenLastCalledWith(tag, { skip: 20, limit: 20 });
  } finally {
    await act(async () => root.unmount());
  }
});
