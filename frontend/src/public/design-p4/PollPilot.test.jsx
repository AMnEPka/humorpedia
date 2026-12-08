import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import ModuleRenderer from '../components/ModuleRenderer';
import { publicApi } from '../utils/api';
import { DesignPilotFrame, DesignPilotProvider } from './DesignPilot';

jest.mock('../utils/api', () => ({ publicApi: { getPoll: jest.fn(), votePoll: jest.fn(), cancelPollVote: jest.fn() } }));

const poll = {
  id: 'p1', question: 'Какой вариант?', archive_mode: false, can_vote: true,
  selected_option_id: null, results_visible: true, total_votes: 23,
  options: [{ id: 'a', text: 'Первый', percent: 4.3, votes: 1 }, { id: 'b', text: 'Второй', percent: 95.7, votes: 22 }],
};
const module = { type: 'poll', data: { poll_id: poll.id } };
let host;
let root;

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

async function mount() {
  await act(async () => root.render(<MemoryRouter initialEntries={['/articles/example?design=p4']}>
    <DesignPilotProvider><DesignPilotFrame><ModuleRenderer module={module} /></DesignPilotFrame></DesignPilotProvider>
  </MemoryRouter>));
  return host.querySelector('.hp-poll');
}

test('P4 hides early results, locks a pending POST, and preserves the choice on a retryable failure', async () => {
  publicApi.getPoll.mockResolvedValue({ data: poll });
  const section = await mount();
  expect(section.querySelector('.hp-poll-result')).toBeNull();
  expect(section.textContent).not.toContain('23');
  expect(section.querySelector('[aria-label="Отменить голос"]')).toBeNull();
  const submit = section.querySelector('button[type="submit"]');
  expect(submit.disabled).toBe(true);
  const radio = section.querySelector('input[value="a"]');
  await act(async () => radio.click());
  expect(radio.checked).toBe(true);
  expect(section.querySelector('.hp-poll-result')).toBeNull();

  let fail;
  publicApi.votePoll.mockReturnValueOnce(new Promise((_, reject) => { fail = reject; }));
  const form = section.querySelector('form');
  const send = () => form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
  await act(async () => { send(); send(); });
  expect(publicApi.votePoll).toHaveBeenCalledTimes(1);
  expect(publicApi.votePoll).toHaveBeenCalledWith('p1', 'a');
  expect(section.querySelector('fieldset').disabled).toBe(true);
  expect(section.querySelector('.hp-poll-result')).toBeNull();

  await act(async () => fail({ response: { status: 503, data: { detail: [{ msg: 'Ошибка' }] } } }));
  expect(section.querySelector('[role="alert"]').textContent).toBe('Не удалось сохранить голос');
  expect(radio.checked).toBe(true);
  expect(submit.disabled).toBe(false);

  publicApi.votePoll.mockResolvedValueOnce({ data: { ...poll, can_vote: false, selected_option_id: 'b' } });
  submit.focus();
  await act(async () => send());
  expect(section.querySelector('input')).toBeNull();
  expect(section.textContent).toContain('Голос учтён');
  expect(document.activeElement).toBe(section.querySelector('[role="status"]'));
  expect(section.textContent).toContain('Всего голосов: 23');
  const rows = [...section.querySelectorAll('.hp-poll-result')];
  expect(rows.map(row => row.querySelector('.hp-poll-answer > span').textContent)).toEqual(['Первый', 'Второй']);
  expect(rows[0].textContent).toContain('4,3%');
  expect(rows[0].querySelector('.hp-poll-personal')).toBeNull();
  expect(rows[1].querySelector('.hp-poll-personal').textContent.trim()).toBe('Ваш выбор');
});

test.each([401, 403])('P4 vote errors %i show the currently unavailable state without clearing the choice', async code => {
  publicApi.getPoll.mockResolvedValue({ data: poll });
  publicApi.votePoll.mockRejectedValueOnce({ response: { status: code, data: { detail: 'Войдите в аккаунт.' } } });
  const section = await mount();
  if (code === 401) publicApi.getPoll.mockRejectedValueOnce(new Error('Connection unavailable'));
  const radio = section.querySelector('input[value="a"]');
  await act(async () => radio.click());
  await act(async () => section.querySelector('button[type="submit"]').click());
  expect(section.querySelector('[role="alert"]').textContent).toBe('Голосование сейчас недоступно.');
  expect(radio.checked).toBe(true);
  expect(section.querySelector('.hp-poll-result')).toBeNull();
});

test('an expired browser session is refreshed before the visitor retries their chosen answer', async () => {
  publicApi.getPoll.mockResolvedValue({ data: poll });
  publicApi.votePoll.mockRejectedValueOnce({ response: { status: 401 } });
  const section = await mount();
  await act(async () => section.querySelector('input[value="a"]').click());
  await act(async () => section.querySelector('button[type="submit"]').click());
  expect(publicApi.getPoll).toHaveBeenCalledTimes(2);
  expect(publicApi.votePoll).toHaveBeenCalledTimes(1);
  expect(section.querySelector('[role="alert"]').textContent).toContain('Попробуйте ещё раз');
  expect(section.querySelector('input[value="a"]').checked).toBe(true);
  expect(section.querySelector('.hp-poll-result')).toBeNull();
});

test('a closed archive ignores personal markings and handles invalid result values without exposing controls', async () => {
  publicApi.getPoll.mockResolvedValue({ data: {
    ...poll, archive_mode: true, can_vote: false, selected_option_id: 'b',
    options: [{ ...poll.options[0], percent: 120 }, { ...poll.options[1], text: '<img src="/evil">', percent: 'invalid', votes: -1 }],
  } });
  const section = await mount();
  expect(section.textContent).toContain('Опрос закрыт');
  expect(section.textContent).toContain('Голосование завершено');
  expect(section.querySelector('input, button, img, .hp-poll-personal')).toBeNull();
  const rows = [...section.querySelectorAll('.hp-poll-result')];
  expect(rows[0].querySelector('.hp-poll-fill').style.width).toBe('100%');
  expect(rows[1].querySelector('.hp-poll-fill')).toBeNull();
  expect(rows[1].textContent).toContain('<img src="/evil">');
  expect(publicApi.votePoll).not.toHaveBeenCalled();
});

test('retrying a vote that was already recorded refreshes the confirmed server selection', async () => {
  publicApi.getPoll.mockResolvedValueOnce({ data: poll })
    .mockResolvedValueOnce({ data: { ...poll, can_vote: false, selected_option_id: 'a' } });
  publicApi.votePoll.mockRejectedValueOnce({ response: { status: 409 } });
  const section = await mount();
  await act(async () => section.querySelector('input[value="a"]').click());
  await act(async () => section.querySelector('button[type="submit"]').click());
  expect(publicApi.getPoll).toHaveBeenCalledTimes(2);
  expect(section.textContent).toContain('Голос учтён');
  expect(section.querySelector('[role="alert"], input')).toBeNull();
});

test('a lost cancellation response is reconciled against the saved state without repeating the write', async () => {
  publicApi.getPoll.mockResolvedValueOnce({ data: { ...poll, can_vote: false, selected_option_id: 'b' } })
    .mockResolvedValueOnce({ data: poll });
  publicApi.cancelPollVote.mockRejectedValueOnce(new Error('Connection lost'));
  const section = await mount();
  await act(async () => section.querySelector('[aria-label="Отменить голос"]').click());
  expect(publicApi.cancelPollVote).toHaveBeenCalledTimes(1);
  expect(publicApi.getPoll).toHaveBeenCalledTimes(2);
  expect(section.textContent).toContain('Голос отменён');
  expect(section.querySelector('.hp-poll-result, [role="alert"]')).toBeNull();
});

test('P4 offers a retry after a failed load and preserves a hidden 404', async () => {
  publicApi.getPoll.mockRejectedValueOnce({ response: { status: 503 } })
    .mockRejectedValueOnce({ response: { status: 404 } });
  const section = await mount();
  expect(section.querySelector('[role="alert"]').textContent).toBe('Не удалось загрузить опрос');
  await act(async () => section.querySelector('button').click());
  expect(host.querySelector('.hp-poll')).toBeNull();
});

test('P4 cancels only after the server confirms removal, preserving results on error and returning focus', async () => {
  publicApi.getPoll.mockResolvedValue({ data: { ...poll, can_vote: false, selected_option_id: 'b' } });
  const section = await mount();
  const cancel = section.querySelector('[aria-label="Отменить голос"]');
  expect(cancel.title).toBe('Отменить голос');

  let fail;
  publicApi.cancelPollVote.mockReturnValueOnce(new Promise((_, reject) => { fail = reject; }));
  cancel.focus();
  await act(async () => { cancel.click(); cancel.click(); });
  expect(publicApi.cancelPollVote).toHaveBeenCalledTimes(1);
  expect(publicApi.cancelPollVote).toHaveBeenCalledWith('p1');
  expect(cancel.disabled).toBe(true);
  expect(section.querySelector('[role="status"]').textContent).toBe('Отменяем голос…');
  expect(section.querySelector('.hp-poll-result')).not.toBeNull();
  cancel.blur();

  await act(async () => fail({ response: { status: 503 } }));
  expect(section.querySelector('[role="alert"]').textContent).toBe('Не удалось отменить голос');
  expect(cancel.disabled).toBe(false);
  expect(document.activeElement).toBe(cancel);
  expect(section.querySelector('.hp-poll-personal')).not.toBeNull();

  publicApi.cancelPollVote.mockResolvedValueOnce({ data: poll });
  await act(async () => cancel.click());
  expect(section.querySelector('[aria-label="Отменить голос"], .hp-poll-result, [role="alert"]')).toBeNull();
  expect(section.textContent).toContain('Голос отменён');
  expect(section.querySelector('input:checked')).toBeNull();
  const first = section.querySelector('input[value="a"]');
  expect(document.activeElement).toBe(first);
  expect(section.querySelector('button[type="submit"]').disabled).toBe(true);

  publicApi.votePoll.mockResolvedValueOnce({ data: { ...poll, can_vote: false, selected_option_id: 'a' } });
  await act(async () => first.click());
  await act(async () => section.querySelector('button[type="submit"]').click());
  expect(publicApi.votePoll).toHaveBeenCalledWith('p1', 'a');
  expect(section.querySelector('[aria-label="Отменить голос"]')).not.toBeNull();
});
