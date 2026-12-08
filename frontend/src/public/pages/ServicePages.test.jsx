import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import SupportPage from './SupportPage';
import NotFoundPage from './NotFoundPage';
import publicApi from '../utils/api';

jest.mock('../utils/api', () => ({ __esModule: true, default: { getSupportPage: jest.fn() } }));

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
  delete window.__PUBLIC_HTML_ENABLED__;
  jest.useRealTimers();
  jest.restoreAllMocks();
});

test('support reads its service endpoint and retains source text without article controls', async () => {
  publicApi.getSupportPage.mockResolvedValue({ data: { title: 'Поддержать проект', modules: [
    { id: 'source', type: 'text_block', data: { content: '<p>Авторский текст поддержки</p>' } },
  ] } });
  await act(async () => root.render(<MemoryRouter initialEntries={['/support']}><SupportPage /></MemoryRouter>));
  expect(publicApi.getSupportPage).toHaveBeenCalledTimes(1);
  expect(host.querySelector('h1').textContent).toBe('Поддержать проект');
  expect(host.textContent).toContain('Авторский текст поддержки');
  expect(host.textContent).not.toMatch(/Оценить статью|Читайте также|Статьи/);
  expect(host.querySelector('[data-kind="article"]')).toBeNull();
});

test('support does not revive legacy text when configured modules are hidden', async () => {
  publicApi.getSupportPage.mockResolvedValue({ data: { title: 'Поддержать проект', content: 'Старая версия', modules: [
    { type: 'text_block', visible: false, data: { content: 'Снятая версия' } },
  ] } });
  await act(async () => root.render(<MemoryRouter initialEntries={['/support']}><SupportPage /></MemoryRouter>));
  expect(host.textContent).not.toMatch(/Старая версия|Снятая версия/);
});

test('removed page requests metadata once without a render loop', async () => {
  jest.useFakeTimers();
  window.__PUBLIC_HTML_ENABLED__ = true;
  const previousFetch = global.fetch;
  global.fetch = jest.fn().mockResolvedValue({ status: 404 });
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/about']}><NotFoundPage /></MemoryRouter>));
    await act(async () => { jest.runOnlyPendingTimers(); });
    await act(async () => { jest.runOnlyPendingTimers(); });
    expect(global.fetch).toHaveBeenCalledTimes(1);
    expect(host.querySelector('h1').textContent).toBe('Страница не найдена');
  } finally {
    global.fetch = previousFetch;
  }
});
