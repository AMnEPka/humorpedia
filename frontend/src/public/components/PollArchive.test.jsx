import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import ModuleRenderer from './ModuleRenderer';
import { publicApi } from '../utils/api';

jest.mock('../utils/api', () => ({ publicApi: { getPoll: jest.fn(), votePoll: jest.fn() } }));

let container;
let root;
beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

test('historical poll shows totals without voting or an account prompt', async () => {
  publicApi.getPoll.mockResolvedValue({ data: {
    id: 'p1', question: 'Кто победил?', archive_mode: true, can_vote: false,
    selected_option_id: null, results_visible: true, total_votes: 4,
    options: [{ id: 'a', text: 'Первый', votes: 3, percent: 75 }, { id: 'b', text: 'Второй', votes: 1, percent: 25 }],
  } });
  await act(async () => root.render(<ModuleRenderer module={{ id: 'm', type: 'poll', visible: true, data: { poll_id: 'p1' } }} />));
  expect(container.textContent).toContain('Кто победил?');
  expect(container.textContent).toContain('Опрос закрыт');
  expect(container.textContent).toContain('Всего голосов: 4');
  expect(container.querySelector('input[type="radio"]')).toBeNull();
  expect([...container.querySelectorAll('button')].some(button => button.textContent.includes('Проголосовать'))).toBe(false);
  expect(container.textContent).not.toContain('личный кабинет');
  expect(publicApi.votePoll).not.toHaveBeenCalled();
});
