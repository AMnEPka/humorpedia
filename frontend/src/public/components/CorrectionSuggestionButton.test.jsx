import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';

import CorrectionSuggestionButton from './CorrectionSuggestionButton';
import { publicApi } from '../utils/api';


jest.mock('../utils/api', () => ({
  publicApi: {
    createCorrectionSuggestion: jest.fn(),
  },
}));


let host;
let root;
const originalMatchMedia = window.matchMedia;

beforeEach(() => {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  publicApi.createCorrectionSuggestion.mockResolvedValue({ data: { id: 'suggestion-1' } });
  document.title = 'Тестовая страница';
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
  document.body.innerHTML = '';
  window.matchMedia = originalMatchMedia;
  jest.useRealTimers();
  jest.clearAllMocks();
});


test('opens a plain-text correction form for the current page', async () => {
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={['/people/test-person']}>
        <h1>Тестовый человек</h1>
        <CorrectionSuggestionButton />
      </MemoryRouter>
    );
  });

  const trigger = host.querySelector('button[aria-label="Предложить исправление"]');
  expect(trigger).not.toBeNull();
  expect(trigger.getAttribute('aria-haspopup')).toBe('dialog');
  expect(trigger.querySelector('svg').getAttribute('aria-hidden')).toBe('true');
  trigger.focus();
  expect(document.activeElement).toBe(trigger);
  await act(async () => trigger.click());

  expect(document.body.querySelector('[role="dialog"]')).not.toBeNull();
  expect(document.body.textContent).toContain('Укажите раздел и опишите, что нужно исправить');
  expect(document.body.textContent).toContain('Тестовый человек');
  expect(document.body.querySelector('textarea')).not.toBeNull();
  expect(document.body.querySelector('input[type="email"]')).not.toBeNull();
  expect(document.body.querySelector('[contenteditable="true"]')).toBeNull();
  const consent = document.body.querySelector('input[type="checkbox"]');
  expect(consent.checked).toBe(false);
  expect(consent.required).toBe(true);
  expect(consent.labels[0].textContent).toContain('Даю согласие на обработку персональных данных');
});

test('opens the form with one tap on a wide touch screen', async () => {
  window.matchMedia = jest.fn().mockImplementation(query => ({ matches: query === '(pointer: coarse)' }));
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={['/people/test-person']}>
        <CorrectionSuggestionButton />
      </MemoryRouter>
    );
  });

  const trigger = host.querySelector('button[aria-label="Предложить исправление"]');
  await act(async () => trigger.click());
  expect(document.body.querySelector('[role="dialog"]')).not.toBeNull();
  expect(document.body.querySelector('textarea')).not.toBeNull();
});

test('reveals the label on the first mobile tap and opens the form on the second', async () => {
  window.matchMedia = jest.fn().mockReturnValue({ matches: true });
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={['/people/test-person']}>
        <CorrectionSuggestionButton />
      </MemoryRouter>
    );
  });

  const trigger = host.querySelector('button[aria-label="Предложить исправление"]');
  expect(trigger.querySelector('span').className).toContain('hidden');
  await act(async () => trigger.click());
  expect(trigger.querySelector('span').className).not.toContain('hidden');
  expect(document.body.querySelector('textarea')).toBeNull();

  await act(async () => trigger.click());
  expect(document.body.querySelector('textarea')).not.toBeNull();
});

test('collapses the mobile label after five seconds', async () => {
  jest.useFakeTimers();
  window.matchMedia = jest.fn().mockReturnValue({ matches: true });
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={['/people/test-person']}>
        <CorrectionSuggestionButton />
      </MemoryRouter>
    );
  });

  const trigger = host.querySelector('button[aria-label="Предложить исправление"]');
  await act(async () => trigger.click());
  expect(trigger.querySelector('span').className).not.toContain('hidden');
  await act(async () => jest.advanceTimersByTime(5000));
  expect(trigger.querySelector('span').className).toContain('hidden');
  expect(document.body.querySelector('textarea')).toBeNull();
});

test('does not offer a correction on the home page', async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={['/']}><CorrectionSuggestionButton /></MemoryRouter>));
  expect(host.querySelector('button[aria-label="Предложить исправление"]')).toBeNull();
});
