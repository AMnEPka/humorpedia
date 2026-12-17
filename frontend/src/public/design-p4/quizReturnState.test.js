import { quizEntryKey, quizReturnAllowed, quizVersion, readQuizReturn, saveQuizReturn, validQuizAttempt } from './quizReturnState';

const quiz = { slug: 'test-quiz' };
const questions = [{ id: 1, type: 'single', question: 'Вопрос', options: [{ text: 'А', correct: true }, { text: 'Б' }] }];
const version = quizVersion(quiz, questions);
const answered = { screen: 'question', index: 0, answers: [1], reviewOpen: [0], returnReference: 0 };

beforeEach(() => sessionStorage.clear());

test('попытка восстанавливается только при возврате в её запись истории', () => {
  saveQuizReturn('router:old', quiz.slug, version, answered);
  expect(quizReturnAllowed('router:old', 'POP')).toBe(true);
  expect(quizReturnAllowed('router:old', 'PUSH')).toBe(false);
  expect(quizReturnAllowed('router:new', 'POP', { performance: { getEntriesByType: () => [{ type: 'navigate' }] } })).toBe(false);
  expect(readQuizReturn('router:old', quiz.slug, version, questions, true)).toEqual(answered);
  expect(readQuizReturn('router:old', quiz.slug, version, questions, false)).toBeNull();
  expect(readQuizReturn('router:new', quiz.slug, version, questions, true)).toBeNull();
});

test('реальное возвращение документа разрешено, новое открытие и reload запрещены', () => {
  const windowFor = type => ({ performance: { getEntriesByType: () => [{ type }] } });
  expect(quizReturnAllowed('document:unvisited-back', 'POP', windowFor('back_forward'))).toBe(true);
  expect(quizReturnAllowed('document:unvisited-reload', 'POP', windowFor('reload'))).toBe(false);
  expect(quizReturnAllowed('document:unvisited-new', 'POP', windowFor('navigate'))).toBe(false);
});

test('default получает собственный идентификатор без повреждения состояния react-router', () => {
  const history = { state: { usr: { preserved: 'yes' }, idx: 4, key: 'default' }, replaceState(next) { this.state = next; } };
  const browser = { history, location: { pathname: '/quizzes/test', search: '?design=p4', hash: '' }, crypto: { randomUUID: () => 'unique-entry' } };
  const location = { key: 'default', ...browser.location };
  expect(quizEntryKey(location, browser)).toBe('document:unique-entry');
  expect(history.state).toEqual({ usr: { preserved: 'yes' }, idx: 4, key: 'default', __humorpediaQuizEntry: 'unique-entry' });
  expect(quizEntryKey(location, browser)).toBe('document:unique-entry');
  expect(quizEntryKey({ ...location, pathname: '/different' }, browser)).toBeNull();
});

test('изменение вопроса, порядка вариантов или правильного ответа сбрасывает восстановление', () => {
  saveQuizReturn('router:version', quiz.slug, version, answered);
  for (const next of [
    [{ ...questions[0], question: 'Новый текст' }],
    [{ ...questions[0], options: [...questions[0].options].reverse() }],
    [{ ...questions[0], options: questions[0].options.map(option => ({ ...option, correct: !option.correct })) }],
  ]) expect(readQuizReturn('router:version', quiz.slug, quizVersion(quiz, next), next, true)).toBeNull();
  expect(quizVersion(quiz, [{ ...questions[0], reference: { href: '/people/person', title: 'Материал' } }])).toBe(version);
});

test('состояния с пропущенными вопросами, неверными индексами и незавершённым итогом не принимаются', () => {
  for (const attempt of [
    { ...answered, index: 2 }, { ...answered, answers: [99] }, { ...answered, answers: [null] },
    { ...answered, screen: 'result', answers: [] }, { ...answered, screen: 'start', answers: [0] },
  ]) expect(validQuizAttempt(attempt, questions)).toBe(false);
  expect(validQuizAttempt({ ...answered, screen: 'result' }, questions)).toBe(true);
  expect(validQuizAttempt({ ...answered, answers: [' Ответ '] }, [{ type: 'text', correct_answer: 'Ответ' }])).toBe(true);
  expect(validQuizAttempt({ ...answered, answers: [[1, 0]] }, [{ type: 'multiple', options: [{}, {}] }])).toBe(true);
  expect(validQuizAttempt({ ...answered, answers: [[0, 0]] }, [{ type: 'multiple', options: [{}, {}] }])).toBe(false);
});

test('ограниченное хранилище не ломает квиз и допускает Back внутри документа', () => {
  const browser = { get sessionStorage() { throw new Error('blocked'); } };
  saveQuizReturn('router:blocked', quiz.slug, version, answered, browser);
  expect(readQuizReturn('router:blocked', quiz.slug, version, questions, true, browser)).toEqual(answered);
});
