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

test('requires a separate, initially unchecked consent before contacting the editors', async () => {
  const consent = host.querySelector('input[type="checkbox"]');
  expect(consent.checked).toBe(false);
  expect(consent.required).toBe(true);
  expect(consent.labels[0].textContent).toContain('Даю согласие на обработку персональных данных');
  expect(host.querySelector('details summary').textContent).toBe('Текст согласия');

  await submit();

  expect(publicApi.createCorrectionSuggestion).not.toHaveBeenCalled();
  expect(host.querySelector('#message').value).toBe('Содержимое обращения.');
});

test('sends the form to the editorial queue and displays its receipt', async () => {
  publicApi.createCorrectionSuggestion.mockResolvedValue({ status: 202, data: { accepted: true, id: 'contact-1' } });
  host.querySelector('input[type="checkbox"]').checked = true;

  await submit();

  expect(publicApi.createCorrectionSuggestion).toHaveBeenCalledWith({
    page_path: '/contacts', page_title: 'Контакты', section: 'Тестовое обращение',
    sender_name: 'Тестовый читатель', email: 'reader@example.com', message: 'Содержимое обращения.', website: '',
    consent_accepted: true, consent_version: '2026-11-17-local',
  });
  expect(host.querySelector('[role="status"]').textContent).toContain('contact-1');
  expect(host.querySelector('#message').value).toBe('');
  expect(host.querySelector('input[type="checkbox"]').checked).toBe(false);
});

test('retains the draft when storage fails or the response has no receipt', async () => {
  publicApi.createCorrectionSuggestion
    .mockRejectedValueOnce({ response: { status: 503 } })
    .mockResolvedValueOnce({ status: 202, data: { accepted: true } });
  host.querySelector('input[type="checkbox"]').checked = true;

  await submit();
  expect(host.querySelector('[role="alert"]').textContent).toMatch(/не удалось отправить/i);
  await submit();
  expect(host.querySelector('[role="alert"]').textContent).toMatch(/не удалось подтвердить/i);
  expect(host.querySelector('#message').value).toBe('Содержимое обращения.');
  expect(host.querySelector('input[type="checkbox"]').checked).toBe(true);
  expect(host.querySelector('[role="status"]')).toBeNull();
});
