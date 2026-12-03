import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import RelatedContentSettingsPage, { DEFAULT_SETTINGS, normalizeSettings } from './RelatedContentSettingsPage';
import { recommendationSettingsApi } from '../utils/api';

jest.mock('../utils/api', () => ({
  getErrorMessage: (_error, fallback) => fallback,
  recommendationSettingsApi: { get: jest.fn(), update: jest.fn(), searchPages: jest.fn() },
}));

beforeEach(() => {
  global.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

test('по умолчанию включает согласованные типы, но не новости', () => {
  expect(DEFAULT_SETTINGS.max_items).toBe(3);
  expect(DEFAULT_SETTINGS.result_types).toEqual([
    'article', 'person', 'kvn_team', 'show_team', 'show', 'city', 'kvn', 'quiz',
  ]);
  expect(DEFAULT_SETTINGS.apply_to).toEqual({
    articles: true,
    news: true,
    people: true,
    kvn_teams: true,
    show_teams: true,
    shows: true,
    cities: true,
    kvn: true,
  });
});

test('дополняет отсутствующие поля сохранённых настроек значениями по умолчанию', () => {
  expect(normalizeSettings({ max_items: 6, result_types: ['person'], apply_to: { cities: false } })).toEqual({
    ...DEFAULT_SETTINGS,
    max_items: 6,
    result_types: ['person'],
    apply_to: { ...DEFAULT_SETTINGS.apply_to, cities: false },
  });
});

test('находит страницу по типу и названию, сохраняет запрет и позволяет убрать его', async () => {
  const page = {
    type: 'kvn_team', id: 'ngu-2', title: 'НГУ (2-й состав)',
    type_label: 'Команда КВН', url: '/kvn/teams/ngu-2',
  };
  recommendationSettingsApi.get.mockResolvedValue({ data: { ...DEFAULT_SETTINGS, excluded_items: [] } });
  recommendationSettingsApi.searchPages.mockResolvedValue({ data: { items: [page] } });
  recommendationSettingsApi.update.mockImplementation(async data => ({ data }));
  const host = document.createElement('div');
  document.body.appendChild(host);
  const root = createRoot(host);
  try {
    await act(async () => root.render(<RelatedContentSettingsPage />));
    const typeSelect = host.querySelector('[aria-label="Тип исключаемой страницы"]');
    expect(typeSelect).not.toBeNull();
    await act(async () => {
      const nativeSetter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set;
      nativeSetter.call(typeSelect, 'kvn_team');
      typeSelect.dispatchEvent(new Event('change', { bubbles: true }));
    });
    const search = host.querySelector('input[aria-label="Поиск исключаемой страницы"]');
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(search, 'НГУ');
      search.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await act(async () => new Promise(resolve => setTimeout(resolve, 300)));
    expect(recommendationSettingsApi.searchPages).toHaveBeenCalledWith({ content_type: 'kvn_team', search: 'НГУ' });
    const add = host.querySelector('button[aria-label="Исключить НГУ (2-й состав)"]');
    expect(add).not.toBeNull();
    await act(async () => add.click());
    expect(host.querySelector('[aria-label="Убрать исключение НГУ (2-й состав)"]')).not.toBeNull();
    expect(host.querySelector('button[aria-label="Исключить НГУ (2-й состав)"]')).toBeNull();
    await act(async () => host.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
    expect(recommendationSettingsApi.update.mock.calls[0][0].excluded_items).toEqual([page]);
    await act(async () => host.querySelector('[aria-label="Убрать исключение НГУ (2-й состав)"]').click());
    await act(async () => host.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
    expect(recommendationSettingsApi.update.mock.calls[1][0].excluded_items).toEqual([]);
  } finally {
    await act(async () => root.unmount());
    host.remove();
  }
});

test('заменяет единственное глобальное закрепление и позволяет снять его', async () => {
  const oldPin = { type: 'article', id: 'old', title: 'Прежняя статья', url: '/articles/old' };
  const newPin = { type: 'article', id: 'new', title: 'Новая статья', url: '/articles/new' };
  recommendationSettingsApi.get.mockResolvedValue({ data: { ...DEFAULT_SETTINGS, pinned_item: oldPin } });
  recommendationSettingsApi.searchPages.mockResolvedValue({ data: { items: [newPin] } });
  recommendationSettingsApi.update.mockImplementation(async data => ({ data }));
  const host = document.createElement('div');
  document.body.appendChild(host);
  const root = createRoot(host);
  try {
    await act(async () => root.render(<RelatedContentSettingsPage />));
    expect(host.textContent).toContain('Прежняя статья');
    const search = host.querySelector('input[aria-label="Поиск закрепляемой страницы"]');
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(search, 'Новая');
      search.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await act(async () => new Promise(resolve => setTimeout(resolve, 300)));
    await act(async () => host.querySelector('button[aria-label="Закрепить Новая статья"]').click());
    expect(host.textContent).not.toContain('Прежняя статья');
    await act(async () => host.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
    expect(recommendationSettingsApi.update.mock.calls[0][0].pinned_item).toEqual(newPin);
    await act(async () => host.querySelector('[aria-label="Убрать закрепление"]').click());
    await act(async () => host.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
    expect(recommendationSettingsApi.update.mock.calls[1][0].pinned_item).toBeNull();
  } finally {
    await act(async () => root.unmount());
    host.remove();
  }
});
