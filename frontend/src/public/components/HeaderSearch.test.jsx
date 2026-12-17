import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import Header from './Header';
import publicApi from '../utils/api';

const mockNavigate = jest.fn();

jest.mock('react-router-dom', () => ({
  ...jest.requireActual('react-router-dom'),
  useNavigate: () => mockNavigate,
}));

jest.mock('../utils/api', () => ({
  __esModule: true,
  default: {
    getSectionNavigation: jest.fn(),
    searchAutocomplete: jest.fn(),
  },
}));

let host;
let root;

beforeEach(() => {
  jest.useFakeTimers();
  jest.clearAllMocks();
  publicApi.getSectionNavigation.mockResolvedValue({ data: { items: [] } });
  publicApi.searchAutocomplete.mockResolvedValue({
    data: [
      { id: 'person-1', title: 'Александр Гудков', type: 'person', path: '/people/aleksandr-gudkov' },
      { id: 'show-1', title: 'Вечернее шоу', type: 'content', source_type: 'show',
        search_excerpt: 'Александр Гудков появился в выпуске.', path: '/shows/evening/season-1' },
    ],
  });
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
  jest.useRealTimers();
});

test('offers the full search page after autocomplete suggestions', async () => {
  await act(async () => {
    root.render(
      <MemoryRouter>
        <Header />
      </MemoryRouter>
    );
  });

  const input = host.querySelector('input[aria-label="Поиск по энциклопедии"]');
  const valueSetter = Object.getOwnPropertyDescriptor(
    window.HTMLInputElement.prototype,
    'value'
  ).set;
  await act(async () => {
    valueSetter.call(input, 'Гу');
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => {
    jest.advanceTimersByTime(300);
    await Promise.resolve();
  });

  expect(publicApi.searchAutocomplete).toHaveBeenCalledWith('Гу');
  expect(host.textContent).toContain('Александр Гудков');
  const bodyLink = host.querySelector('a[href="/shows/evening/season-1"]');
  expect(bodyLink.querySelector('small').textContent).toBe('Содержимое');
  expect(bodyLink.textContent).toContain('Александр Гудков появился в выпуске.');

  const allResultsButton = host.querySelector('button[aria-label="Показать все результаты по запросу «Гу»"]');
  expect(allResultsButton).toBeTruthy();

  await act(async () => allResultsButton.click());
  expect(mockNavigate).toHaveBeenCalledWith('/search?q=%D0%93%D1%83');
});

test('the home search placeholder stays still while article pages retain examples', async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={['/']}><Header /></MemoryRouter>));
  await act(async () => jest.advanceTimersByTime(10800));
  expect(host.querySelector('.hp-p4-search-example')).toBeNull();
  await act(async () => root.unmount());
  root = createRoot(host);
  await act(async () => root.render(<MemoryRouter initialEntries={['/articles/test']}><Header /></MemoryRouter>));
  await act(async () => jest.advanceTimersByTime(3600));
  expect(host.querySelector('.hp-p4-search-example')).not.toBeNull();
});
