import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import HomepageUpdatesEditor from './HomepageUpdatesEditor';
import { homepageApi } from '../utils/api';

jest.mock('../utils/api', () => ({ homepageApi: { updates: jest.fn(), updateOptions: jest.fn(), addUpdate: jest.fn(), decideUpdate: jest.fn() }, getErrorMessage: (_error, fallback) => fallback }));
let host;
let root;
const candidate = { id: 'candidate', kind: 'person', title: 'Тестовый человек', path: '/people/test', at: '2026-12-01T22:30:00Z', status: 'pending', revision: 'revision', reason: 'Уточнена биография', current: true,
  changes: [{ field: 'module:text', label: 'Биография', before: 'Родился в 1986 году.', after: 'Родился в 1987 году.' }] };
const input = async (element, value) => act(async () => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(element, value); element.dispatchEvent(new Event('input', { bubbles: true })); });
const labelled = text => [...host.querySelectorAll('label')].find(label => label.textContent.includes(text))?.querySelector('input');
const button = text => [...host.querySelectorAll('button')].find(node => node.textContent === text);
beforeEach(() => {
  homepageApi.updates.mockResolvedValue({ data: { items: [candidate] } });
  homepageApi.decideUpdate.mockResolvedValue({ data: {} });
  homepageApi.addUpdate.mockResolvedValue({ data: {} });
  homepageApi.updateOptions.mockResolvedValue({ data: [{ id: 'person', title: 'Выбранная страница', path: '/people/person' }] });
  host = document.createElement('div'); document.body.appendChild(host); root = createRoot(host);
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); jest.clearAllMocks(); });

test('editor reviews exact readable differences, edits the public label and confirms its revision', async () => {
  await act(async () => root.render(<HomepageUpdatesEditor />));
  expect(host.querySelector('#recent-updates')).not.toBeNull();
  expect(host.textContent).toContain('Родился в 1986 году.');
  expect(host.textContent).toContain('Родился в 1987 году.');
  expect(host.querySelector('time').textContent).toBe('02.12.2026');
  expect(homepageApi.decideUpdate).not.toHaveBeenCalled();
  await input(labelled('Подпись для главной'), 'Уточнён год рождения');
  await act(async () => button('Подтвердить для главной').click());
  expect(homepageApi.decideUpdate).toHaveBeenCalledWith('candidate', { expected_revision: 'revision', decision: 'approve', reason: 'Уточнён год рождения' });
});

test('stale candidates cannot be approved and can be hidden', async () => {
  homepageApi.updates.mockResolvedValue({ data: { items: [{ ...candidate, current: false }] } });
  await act(async () => root.render(<HomepageUpdatesEditor />));
  expect(button('Подтвердить для главной').disabled).toBe(true);
  await act(async () => button('Скрыть эту запись').click());
  expect(homepageApi.decideUpdate).toHaveBeenCalledWith('candidate', { expected_revision: 'revision', decision: 'hide' });
});

test('manual creation resets a stale selection and creates only a pending proposal using Moscow time', async () => {
  await act(async () => root.render(<HomepageUpdatesEditor />));
  expect(host.querySelector('details').compareDocumentPosition(host.querySelector('ul.space-y-4')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  await input(labelled('Название или адрес'), 'страница');
  await act(async () => button('Найти страницу').click());
  await act(async () => [...host.querySelectorAll('button')].find(node => node.textContent.includes('Выбранная страница')).click());
  await input(labelled('Что изменилось'), 'Обновлён состав');
  await input(labelled('Дата и время правки'), '2026-12-10T10:15');
  expect(button('Добавить в предложения').disabled).toBe(false);
  await input(labelled('Название или адрес'), 'другая');
  expect(button('Добавить в предложения').disabled).toBe(true);
  await act(async () => button('Найти страницу').click());
  await act(async () => [...host.querySelectorAll('button')].find(node => node.textContent.includes('Выбранная страница')).click());
  await act(async () => button('Добавить в предложения').click());
  expect(homepageApi.addUpdate).toHaveBeenCalledWith({ kind: 'person', page_id: 'person', reason: 'Обновлён состав', changed_at: '2026-12-10T07:15:00.000Z' });
  expect(homepageApi.decideUpdate).not.toHaveBeenCalled();
});
