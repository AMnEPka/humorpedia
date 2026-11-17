import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';

import ContactsPage from './ContactsPage';
import { publicApi } from '../utils/api';

jest.mock('../utils/htmlPilot', () => ({ usePublicPageReady: jest.fn() }));
jest.mock('../utils/api', () => ({ publicApi: { createCorrectionSuggestion: jest.fn() } }));

let host;
let root;

beforeEach(async () => {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  jest.spyOn(window, 'alert').mockImplementation(() => {});
  await act(async () => root.render(<MemoryRouter><ContactsPage /></MemoryRouter>));
  host.querySelector('#name').value = 'Тестовый читатель';
  host.querySelector('#email').value = 'reader@example.com';
  host.querySelector('#subject').value = 'Тестовое обращение';
  host.querySelector('#message').value = 'Содержимое обращения.';
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
  jest.restoreAllMocks();
  jest.clearAllMocks();
});

async function submit() {
  await act(async () => host.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
}

test('sends the form to the editorial queue and displays its receipt', async () => {
  publicApi.createCorrectionSuggestion.mockResolvedValue({ status: 202, data: { accepted: true, id: 'contact-1' } });

  await submit();

  expect(publicApi.createCorrectionSuggestion).toHaveBeenCalledWith({
    page_path: '/contacts', page_title: 'Контакты', section: 'Тестовое обращение',
    sender_name: 'Тестовый читатель', email: 'reader@example.com', message: 'Содержимое обращения.', website: '',
  });
  expect(host.querySelector('[role="status"]').textContent).toContain('contact-1');
  expect(host.querySelector('#message').value).toBe('');
});

test('retains the draft when storage fails or the response has no receipt', async () => {
  publicApi.createCorrectionSuggestion
    .mockRejectedValueOnce({ response: { status: 503 } })
    .mockResolvedValueOnce({ status: 202, data: { accepted: true } });

  await submit();
  expect(host.querySelector('[role="alert"]').textContent).toMatch(/не удалось отправить/i);
  await submit();
  expect(host.querySelector('[role="alert"]').textContent).toMatch(/не удалось подтвердить/i);
  expect(host.querySelector('#message').value).toBe('Содержимое обращения.');
  expect(host.querySelector('[role="status"]')).toBeNull();
});
