import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import EpisodeQuestionArchive from './EpisodeQuestionArchive';
import { publicApi } from '../utils/api';

jest.mock('../utils/api', () => ({
  publicApi: {
    getEpisodeArchive: jest.fn(),
    getShowEpisode: jest.fn(),
  },
}));

const archive = {
  archive_key: 'gromkiy-vopros',
  title: 'Громкий вопрос',
  total: 1,
  episodes: [{ id: 'episode-1', episode_number: 7, guest: 'Анна', question_count: 2, answer_count: 1, source_url: 'https://example.test/video' }],
};
const episode = {
  id: 'episode-1', archive_key: 'gromkiy-vopros', episode_number: 7, guest: 'Анна',
  guest_url: '/people/anna', source_url: 'https://example.test/video', air_date: null,
  questions: [
    { id: 'q1', round: 'main', order: 1, text: 'Первый вопрос', answer: 'Первый ответ', start_seconds: 12, end_seconds: 20 },
    { id: 'q2', round: 'extra', order: 2, text: 'Второй вопрос', answer: null, start_seconds: null, end_seconds: null },
  ],
};

let container;
let root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  publicApi.getEpisodeArchive.mockResolvedValue({ data: archive });
  publicApi.getShowEpisode.mockResolvedValue({ data: episode });
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  jest.clearAllMocks();
});

async function renderArchive() {
  await act(async () => { root.render(<EpisodeQuestionArchive archiveKey="gromkiy-vopros" title="Громкий вопрос" />); });
}

function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

async function settle(promise) {
  await act(async () => { await promise; });
}

function findEpisodeButton(number) {
  return [...container.querySelectorAll('button')].find(button => button.textContent.includes(`Выпуск ${number}`));
}

test('ищет выпуски, открывает выбранный выпуск и показывает раунды, ответы и источник', async () => {
  await renderArchive();

  expect(publicApi.getEpisodeArchive).toHaveBeenCalledWith('gromkiy-vopros', { search: '', skip: 0, limit: 20 });
  const search = container.querySelector('[aria-label="Поиск по выпускам"]');
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(search, 'Анна');
    search.dispatchEvent(new Event('input', { bubbles: true }));
    await new Promise(resolve => setTimeout(resolve, 350));
  });
  expect(publicApi.getEpisodeArchive).toHaveBeenLastCalledWith('gromkiy-vopros', { search: 'Анна', skip: 0, limit: 20 });

  const select = [...container.querySelectorAll('button')].find(button => button.textContent.includes('Выпуск 7'));
  await act(async () => { select.click(); });
  expect(container.textContent).toContain('Основной раунд');
  expect(container.textContent).toContain('Дополнительный раунд');
  expect(container.textContent).toContain('Первый ответ');
  expect(container.textContent).toContain('Ответ в архиве не указан');
  expect(container.querySelector('a[href="https://example.test/video"]')).not.toBeNull();
  expect(container.querySelector('a[href="/people/anna"]')).not.toBeNull();
  expect(container.textContent).toContain('00:12');
});

test('объясняет пустой исходный выпуск и не выдумывает его номер', async () => {
  publicApi.getEpisodeArchive.mockResolvedValueOnce({ data: { ...archive, episodes: [{ ...archive.episodes[0], episode_number: null, question_count: 0 }] } });
  publicApi.getShowEpisode.mockResolvedValueOnce({ data: { ...episode, episode_number: null, questions: [] } });
  await renderArchive();
  const button = [...container.querySelectorAll('button')].find(item => item.textContent.includes('Выпуск без номера'));
  expect(button).toBeTruthy();
  await act(async () => { button.click(); });
  expect(container.textContent).toContain('В исходном архиве вопросы этого выпуска не заполнены.');
});

test('отдельно помечает подтверждённую редактором реконструкцию', async () => {
  publicApi.getShowEpisode.mockResolvedValueOnce({ data: { ...episode, questions: [
    { ...episode.questions[0], text: 'Реконструированное задание', text_kind: 'reconstruction' },
  ] } });
  await renderArchive();
  await act(async () => { findEpisodeButton(7).click(); });
  expect(container.textContent).toContain('Реконструированное задание');
  expect(container.textContent).toContain('Реконструкция вопроса, подтверждённая редактором');
});

test('сообщает об ошибке загрузки архива', async () => {
  publicApi.getEpisodeArchive.mockRejectedValueOnce(new Error('offline'));
  await renderArchive();
  expect(container.querySelector('[role="alert"]')?.textContent).toContain('Не удалось загрузить архив');
});

test('игнорирует ошибку и finally от предыдущего поиска, пока загружается новый', async () => {
  const oldSearch = deferred();
  const currentSearch = deferred();
  publicApi.getEpisodeArchive
    .mockResolvedValueOnce({ data: { ...archive, episodes: [], total: 0 } })
    .mockReturnValueOnce(oldSearch.promise)
    .mockReturnValueOnce(currentSearch.promise);
  await renderArchive();

  const search = container.querySelector('[aria-label="Поиск по выпускам"]');
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(search, 'старый');
    search.dispatchEvent(new Event('input', { bubbles: true }));
    await new Promise(resolve => setTimeout(resolve, 270));
  });
  expect(publicApi.getEpisodeArchive).toHaveBeenLastCalledWith('gromkiy-vopros', { search: 'старый', skip: 0, limit: 20 });

  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(search, 'текущий');
    search.dispatchEvent(new Event('input', { bubbles: true }));
    await new Promise(resolve => setTimeout(resolve, 270));
  });
  expect(publicApi.getEpisodeArchive).toHaveBeenLastCalledWith('gromkiy-vopros', { search: 'текущий', skip: 0, limit: 20 });

  await act(async () => { oldSearch.reject(new Error('stale failure')); await Promise.resolve(); });
  expect(container.querySelector('[role="alert"]')).toBeNull();
  expect(container.querySelector('[role="status"]')?.textContent).toContain('Загружаем выпуски');

  currentSearch.resolve({ data: { ...archive, episodes: [{ ...archive.episodes[0], guest: 'Текущий результат' }], total: 1 } });
  await settle(currentSearch.promise);
  expect(container.textContent).toContain('Текущий результат');
});

test('поздний ответ от предыдущего archiveKey не заменяет новую выдачу', async () => {
  const oldArchive = deferred();
  const currentArchive = deferred();
  publicApi.getEpisodeArchive.mockReturnValueOnce(oldArchive.promise).mockReturnValueOnce(currentArchive.promise);
  await act(async () => { root.render(<EpisodeQuestionArchive archiveKey="kontakty" title="Контакты" />); });
  await act(async () => { root.render(<EpisodeQuestionArchive archiveKey="gromkiy-vopros" title="Громкий вопрос" />); });

  currentArchive.resolve({ data: { ...archive, episodes: [{ ...archive.episodes[0], guest: 'Новый архив' }], total: 1 } });
  await settle(currentArchive.promise);
  oldArchive.resolve({ data: { ...archive, episodes: [{ ...archive.episodes[0], guest: 'Старый архив' }], total: 1 } });
  await settle(oldArchive.promise);

  expect(container.textContent).toContain('Новый архив');
  expect(container.textContent).not.toContain('Старый архив');
  expect(publicApi.getEpisodeArchive).toHaveBeenNthCalledWith(1, 'kontakty', { search: '', skip: 0, limit: 20 });
  expect(publicApi.getEpisodeArchive).toHaveBeenNthCalledWith(2, 'gromkiy-vopros', { search: '', skip: 0, limit: 20 });
});

test('поздний ответ деталей не меняет более новый выбор выпуска', async () => {
  const firstEpisode = deferred();
  const secondEpisode = deferred();
  publicApi.getEpisodeArchive.mockResolvedValue({ data: { ...archive, episodes: [
    { ...archive.episodes[0], id: 'episode-a', episode_number: 1 },
    { ...archive.episodes[0], id: 'episode-b', episode_number: 2 },
  ], total: 2 } });
  publicApi.getShowEpisode.mockReturnValueOnce(firstEpisode.promise).mockReturnValueOnce(secondEpisode.promise);
  await renderArchive();

  await act(async () => { findEpisodeButton(1).click(); });
  await act(async () => { findEpisodeButton(2).click(); });
  secondEpisode.resolve({ data: { ...episode, id: 'episode-b', episode_number: 2, guest: 'Второй гость' } });
  await settle(secondEpisode.promise);
  firstEpisode.resolve({ data: { ...episode, id: 'episode-a', episode_number: 1, guest: 'Первый гость' } });
  await settle(firstEpisode.promise);

  expect(container.textContent).toContain('Выпуск 2 · Второй гость');
  expect(container.textContent).not.toContain('Первый гость');
});

test('при смене архива очищает ранее открытый выпуск', async () => {
  publicApi.getEpisodeArchive
    .mockResolvedValueOnce({ data: { ...archive, episodes: [{ ...archive.episodes[0], id: 'episode-old' }] } })
    .mockResolvedValueOnce({ data: { archive_key: 'kontakty', title: 'Контакты', episodes: [], total: 0 } });
  publicApi.getShowEpisode.mockResolvedValueOnce({ data: episode });
  await act(async () => { root.render(<EpisodeQuestionArchive archiveKey="gromkiy-vopros" title="Громкий вопрос" />); });
  await act(async () => { findEpisodeButton(7).click(); });
  expect(container.textContent).toContain('Первый вопрос');

  await act(async () => { root.render(<EpisodeQuestionArchive archiveKey="kontakty" title="Контакты" />); });
  expect(container.textContent).not.toContain('Выпуск 7 · Анна');
  expect(container.textContent).not.toContain('Первый вопрос');
  expect(container.textContent).toContain('В архиве пока нет опубликованных выпусков.');
});

test('отвергает поздний ответ деталей после смены архива', async () => {
  const staleDetail = deferred();
  publicApi.getEpisodeArchive
    .mockResolvedValueOnce({ data: { ...archive, episodes: [{ ...archive.episodes[0], id: 'episode-old' }] } })
    .mockResolvedValueOnce({ data: { archive_key: 'kontakty', title: 'Контакты', episodes: [], total: 0 } });
  publicApi.getShowEpisode.mockReturnValueOnce(staleDetail.promise);
  await act(async () => { root.render(<EpisodeQuestionArchive archiveKey="gromkiy-vopros" title="Громкий вопрос" />); });
  await act(async () => { findEpisodeButton(7).click(); });
  expect(container.textContent).toContain('Загружаем выпуск');

  await act(async () => { root.render(<EpisodeQuestionArchive archiveKey="kontakty" title="Контакты" />); });
  staleDetail.resolve({ data: episode });
  await settle(staleDetail.promise);
  expect(container.textContent).not.toContain('Первый вопрос');
  expect(container.textContent).toContain('В архиве пока нет опубликованных выпусков.');
});
