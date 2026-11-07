import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import ShowEpisodeDraftsPage from './ShowEpisodeDraftsPage';
import api from '../utils/api';

jest.mock('../utils/api', () => ({
  __esModule: true,
  default: { get: jest.fn(), post: jest.fn(), put: jest.fn() },
}));

const draft = {
  id: 'draft-1', archive_key: 'kontakty', status: 'draft', revision: 3,
  episode_number: 8, guest: 'Анна', guest_url: '', source_url: 'https://example.test/video',
  source_video_id: 'video-8', air_date: null, warnings: ['Ответ не подтверждён'],
  questions: [{ id: 'q1', round: 'main', order: 1, text: 'Вопрос', answer: null, evidence: 'На записи ведущий уточняет формулировку', start_seconds: 12, end_seconds: 18 }],
};

let container;
let root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  api.get.mockResolvedValue({ data: { items: [draft], total: 1 } });
  api.put.mockResolvedValue({ data: { ...draft, revision: 4 } });
  api.post.mockResolvedValue({ data: { created: 1, unchanged: 0, ids: ['draft-2'] } });
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  jest.clearAllMocks();
});

async function renderPage() {
  await act(async () => { root.render(<ShowEpisodeDraftsPage />); });
}

function button(label) {
  return [...container.querySelectorAll('button')].find(item => label instanceof RegExp ? label.test(item.textContent.trim()) : item.textContent.trim() === label);
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

async function changeValue(element, value) {
  const prototype = element instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLTextAreaElement.prototype;
  await act(async () => {
    Object.getOwnPropertyDescriptor(prototype, 'value').set.call(element, value);
    element.dispatchEvent(new Event(element instanceof HTMLSelectElement ? 'change' : 'input', { bubbles: true }));
  });
}

test('показывает весь текущий пакет, когда очередь превышает 50 черновиков', async () => {
  const queue = Array.from({ length: 52 }, (_, index) => ({ ...draft, id: `queue-${index}`, guest: `Гость очереди ${index + 1}` }));
  api.get.mockImplementation((_url, { params }) => Promise.resolve({ data: { items: queue.slice(0, params.limit || 50), total: queue.length } }));
  await renderPage();
  expect(container.textContent).toContain('Гость очереди 52');
});

test('догружает следующую страницу очереди после первых ста черновиков', async () => {
  const queue = Array.from({ length: 178 }, (_, index) => ({ ...draft, id: `queue-${index}`, guest: `Гость очереди ${index + 1}` }));
  api.get.mockImplementation((_url, { params }) => Promise.resolve({ data: { items: queue.slice(params.skip || 0, (params.skip || 0) + params.limit), total: queue.length } }));
  await renderPage();
  expect(container.textContent).toContain('Гость очереди 178');
  expect(api.get).toHaveBeenCalledWith('/show-episodes/drafts', { params: { archive_key: undefined, limit: 100, skip: 100 } });
});

test('редактирует выпуск, сохраняет текущую revision и требует подтверждения публикации', async () => {
  await renderPage();
  expect(api.get).toHaveBeenCalledWith('/show-episodes/drafts', { params: { archive_key: undefined, limit: 100 } });
  expect(api.get).toHaveBeenCalledTimes(1);
  expect(container.textContent).toContain('Ответ не подтверждён');
  expect(container.textContent).toContain('На записи ведущий уточняет формулировку');
  expect([...container.querySelectorAll('a')].some(link => link.href === 'https://example.test/video' && link.textContent.includes('00:12'))).toBe(true);

  const answer = container.querySelector('[aria-label="Ответ на вопрос 1"]');
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(answer, 'Подтверждённый ответ');
    answer.dispatchEvent(new Event('input', { bubbles: true }));
  });
  expect(button('Опубликовать выпуск').disabled).toBe(true);
  await act(async () => { button('Сохранить черновик').click(); });
  expect(api.put).toHaveBeenCalledWith('/show-episodes/drafts/draft-1', {
    revision: 3,
    guest: 'Анна',
    episode_number: 8,
    questions: [{ id: 'q1', round: 'main', order: 1, text: 'Вопрос', answer: 'Подтверждённый ответ', evidence: 'На записи ведущий уточняет формулировку', start_seconds: 12, end_seconds: 18 }],
  });

  await act(async () => { button('Опубликовать выпуск').click(); });
  expect(api.post).not.toHaveBeenCalledWith('/show-episodes/drafts/draft-1/publish', expect.anything());
  expect(container.textContent).toContain('Публикация сделает весь выпуск доступным публично');
  await act(async () => { button('Подтвердить публикацию').click(); });
  expect(api.post).toHaveBeenCalledWith('/show-episodes/drafts/draft-1/publish', { revision: 4 });
});

test('показывает реконструкцию отдельно и подтверждает ее только для сохраненной версии', async () => {
  const reconstructedDraft = {
    ...draft,
    questions: [{
      ...draft.questions[0], text: null,
      reconstruction: { text: 'Восстановленная формулировка', reason: 'Смысл следует из ответа ведущего' },
    }],
  };
  api.get.mockResolvedValue({ data: { items: [reconstructedDraft], total: 1 } });
  const savedDraft = { ...reconstructedDraft, revision: 4 };
  const confirmedDraft = {
    ...savedDraft,
    revision: 5,
    reconstruction_reviews: { q1: { fingerprint: 'current', confirmed_at: '2026-10-26T10:00:00Z', confirmed_by: 'editor' } },
  };
  api.put.mockResolvedValueOnce({ data: savedDraft });
  api.post.mockResolvedValueOnce({ data: confirmedDraft });

  await renderPage();
  expect(container.querySelector('[aria-label="Исходный текст вопроса 1"]').value).toBe('');
  expect(container.querySelector('[aria-label="Реконструированный текст вопроса 1"]').value).toBe('Восстановленная формулировка');
  expect(container.querySelector('[aria-label="Основание реконструкции вопроса 1"]').value).toBe('Смысл следует из ответа ведущего');
  expect(container.textContent).toContain('Реконструкция: требуется подтверждение');

  await changeValue(container.querySelector('[aria-label="Реконструированный текст вопроса 1"]'), 'Отредактированная реконструкция');
  expect(button('Подтвердить реконструкцию вопроса 1').disabled).toBe(true);
  await act(async () => button('Подтвердить реконструкцию вопроса 1').click());
  expect(api.post).not.toHaveBeenCalled();

  await act(async () => button('Сохранить черновик').click());
  expect(api.put).toHaveBeenCalledWith('/show-episodes/drafts/draft-1', expect.objectContaining({
    revision: 3,
    questions: [expect.objectContaining({
      text: null,
      reconstruction: { text: 'Отредактированная реконструкция', reason: 'Смысл следует из ответа ведущего' },
    })],
  }));
  expect(button('Подтвердить реконструкцию вопроса 1').disabled).toBe(false);

  await act(async () => button('Подтвердить реконструкцию вопроса 1').click());
  expect(api.post).toHaveBeenCalledWith('/show-episodes/drafts/draft-1/reconstructions/q1/confirm', { revision: 4 });
  expect(container.textContent).toContain('Реконструкция: подтверждена');
  expect(container.textContent).toContain('Подтверждено редактором editor');
  expect(container.textContent).toContain('Revision 5');
});

test('снимает локальное подтверждение измененного вопроса и сохраняет отметки остальных', async () => {
  const questions = ['q1', 'q2', 'q3'].map((id, index) => ({
    ...draft.questions[0], id, text: null,
    reconstruction: { text: `Реконструкция ${index + 1}`, reason: `Основание ${index + 1}` },
  }));
  const reviewedDraft = {
    ...draft,
    questions,
    reconstruction_reviews: Object.fromEntries(questions.map((question, index) => [question.id, {
      fingerprint: `fingerprint-${index + 1}`, confirmed_at: '2026-10-26T10:00:00Z', confirmed_by: 'editor',
    }])),
  };
  api.get.mockResolvedValue({ data: { items: [reviewedDraft], total: 1 } });
  api.put.mockResolvedValueOnce({ data: { ...reviewedDraft, revision: 4, reconstruction_reviews: { q3: reviewedDraft.reconstruction_reviews.q3 } } });

  await renderPage();
  expect(container.textContent.match(/Реконструкция: подтверждена/g)).toHaveLength(3);
  await changeValue(container.querySelector('[aria-label="Исходный текст вопроса 1"]'), 'Новая исходная формулировка');
  expect(container.textContent.match(/Реконструкция: требуется подтверждение/g)).toHaveLength(1);
  expect(container.textContent.match(/Реконструкция: подтверждена/g)).toHaveLength(2);
  expect(button('Подтвердить реконструкцию вопроса 1').disabled).toBe(true);

  await changeValue(container.querySelector('[aria-label="Реконструированный текст вопроса 2"]'), 'Измененная реконструкция 2');
  expect(container.textContent.match(/Реконструкция: требуется подтверждение/g)).toHaveLength(2);
  expect(container.textContent.match(/Реконструкция: подтверждена/g)).toHaveLength(1);
  expect(button('Подтвердить реконструкцию вопроса 2').disabled).toBe(true);
  expect(button('Подтвердить реконструкцию вопроса 3')).toBeUndefined();

  await act(async () => button('Сохранить черновик').click());
  expect(button('Подтвердить реконструкцию вопроса 1').disabled).toBe(false);
  expect(button('Подтвердить реконструкцию вопроса 2').disabled).toBe(false);
  expect(container.textContent.match(/Реконструкция: подтверждена/g)).toHaveLength(1);
});

test('устаревший GET старого архива не заменяет результат последнего выбора', async () => {
  const initialRequest = deferred();
  const archiveRequest = deferred();
  api.get.mockReturnValueOnce(initialRequest.promise).mockReturnValueOnce(archiveRequest.promise);
  await renderPage();

  await changeValue(container.querySelector('select'), 'gromkiy-vopros');
  expect(api.get).toHaveBeenCalledTimes(2);

  await act(async () => archiveRequest.resolve({ data: { items: [{ ...draft, id: 'new-archive-draft', archive_key: 'gromkiy-vopros', guest: 'Новый архив' }], total: 1 } }));
  expect(container.textContent).toContain('Новый архив');
  await act(async () => initialRequest.resolve({ data: { items: [draft], total: 1 } }));
  expect(container.textContent).toContain('Новый архив');
  expect(container.textContent).not.toContain('Анна');
});

test('устаревшая ошибка GET старого архива не очищает новые черновики', async () => {
  const initialRequest = deferred();
  const archiveRequest = deferred();
  api.get.mockReturnValueOnce(initialRequest.promise).mockReturnValueOnce(archiveRequest.promise);
  await renderPage();

  await changeValue(container.querySelector('select'), 'gromkiy-vopros');
  await act(async () => archiveRequest.resolve({ data: { items: [{ ...draft, id: 'new-archive-draft', archive_key: 'gromkiy-vopros', guest: 'Новый архив' }], total: 1 } }));
  await act(async () => initialRequest.reject(new Error('старый запрос завершился ошибкой')));

  expect(container.textContent).toContain('Новый архив');
  expect(container.querySelector('[role="alert"]')).toBeNull();
});

test('защищает несохранённые изменения от выбора черновика/архива, обновления и импорта', async () => {
  const secondDraft = { ...draft, id: 'draft-2', guest: 'Борис' };
  api.get.mockResolvedValue({ data: { items: [draft, secondDraft], total: 2 } });
  await renderPage();
  await changeValue(container.querySelector('[aria-label="Ответ на вопрос 1"]'), 'Несохранённый ответ');

  await act(async () => button(/выпуск 8.*Борис/i)?.click());
  expect(container.textContent).toContain('Несохранённый ответ');
  expect(container.querySelector('[role="status"]')?.textContent).toContain('Сначала сохраните изменения');

  await changeValue(container.querySelector('select'), 'gromkiy-vopros');
  expect(container.querySelector('select').value).toBe('');
  await act(async () => button('Обновить список').click());
  await changeValue(container.querySelector('[aria-label="JSON для импорта"]'), JSON.stringify({ archive_key: 'kontakty', episodes: [{ episode_number: 9 }] }));
  await act(async () => button('Импортировать черновики').click());

  expect(api.get).toHaveBeenCalledTimes(1);
  expect(api.post).not.toHaveBeenCalled();
  expect(container.querySelector('[role="status"]')?.textContent).toContain('Сначала сохраните изменения');
});

test('показывает выпуск без номера и сохраняет пустое значение как null', async () => {
  api.get.mockResolvedValue({ data: { items: [{ ...draft, episode_number: null }], total: 1 } });
  await renderPage();
  expect(container.textContent).toContain('выпуск без номера');
  expect(container.textContent).toContain('Выпуск без номера');

  await act(async () => button('Сохранить черновик').click());
  expect(api.put).toHaveBeenCalledWith('/show-episodes/drafts/draft-1', expect.objectContaining({ episode_number: null }));
});

test('блокирует переключение черновика и архива во время сохранения', async () => {
  const pendingSave = deferred();
  api.get.mockResolvedValue({ data: { items: [draft, { ...draft, id: 'draft-2', guest: 'Борис' }], total: 2 } });
  api.put.mockReturnValueOnce(pendingSave.promise);
  await renderPage();

  await act(async () => button('Сохранить черновик').click());
  expect(container.querySelector('select').disabled).toBe(true);
  expect(button(/выпуск 8.*Борис/i).disabled).toBe(true);
  await act(async () => pendingSave.resolve({ data: { ...draft, revision: 4 } }));
});

test('импортирует JSON и сообщает о конфликте revision без перезаписи', async () => {
  await renderPage();
  const json = container.querySelector('[aria-label="JSON для импорта"]');
  const importBatch = {
    archive_key: 'kontakty',
    episodes: [{
      episode_number: 9, guest: 'Борис', source_url: 'https://vkvideo.ru/video-203677279_9',
      source_video_id: '-203677279_9', questions: [{ id: 'import-q1', round: 'main', order: 1, text: 'Вопрос', answer: null }],
    }],
  };
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(json, JSON.stringify(importBatch));
    json.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => { button('Импортировать черновики').click(); });
  expect(api.post).toHaveBeenCalledWith('/show-episodes/drafts/import', importBatch);

  api.put.mockRejectedValueOnce({ response: { status: 409 } });
  await act(async () => { button('Сохранить черновик').click(); });
  expect(container.querySelector('[role="alert"]')?.textContent).toContain('Изменения уже сохранены другим редактором');
});
