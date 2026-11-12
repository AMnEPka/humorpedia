import { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes, useNavigate } from 'react-router-dom';
import QuizDetailPage from './QuizDetailPage';
import { DesignPilotFrame, DesignPilotProvider } from '../design-p4/DesignPilot';
import { isQuizAnswerCorrect, quizResultForPoints, quizScore } from '../design-p4/quizAttempt';
import { publicApi } from '../utils/api';

jest.mock('../utils/api', () => {
  const publicApi = { getQuiz: jest.fn() };
  return { __esModule: true, publicApi, default: publicApi };
});

const firstQuestion = {
  id: 'first', type: 'single', question: 'Первый вопрос',
  options: [{ text: 'Неверный вариант', correct: false }, { text: 'Верный вариант', correct: true }],
  error_explanation: '<p>Пояснение <a href="/shows/example">со ссылкой</a>.</p>',
};
const secondQuestion = {
  ...firstQuestion, id: 'second', question: 'Второй вопрос', success_explanation: 'Верное пояснение.',
};
const currentQuiz = {
  title: 'Лига Городов', slug: 'liga-gorodov', cover_image: { url: '/media/quiz-cover.png' },
  modules: [
    { type: 'quiz_questions', data: { questions: [firstQuestion, secondQuestion] } },
    { type: 'quiz_results', data: { results: [{ min_score: 1, max_score: 2, title: 'Результат из API' }] } },
  ],
};
const nextQuiz = { title: 'Импровизация. Команды', slug: 'improkom', modules: currentQuiz.modules };
let host;
let root;

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  publicApi.getQuiz.mockImplementation(slug => Promise.resolve({ data: slug === 'improkom' ? nextQuiz : currentQuiz }));
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

function AppRoutes() {
  const navigate = useNavigate();
  return <>
    <button type="button" onClick={() => navigate(-1)}>Назад</button>
    <Routes><Route path="/quizzes/:slug" element={<QuizDetailPage />} /></Routes>
  </>;
}

async function mount(path = '/quizzes/liga-gorodov?design=p4') {
  await act(async () => root.render(<MemoryRouter initialEntries={[path]}>
    <DesignPilotProvider><DesignPilotFrame><AppRoutes /></DesignPilotFrame></DesignPilotProvider>
  </MemoryRouter>));
}

const button = label => [...host.querySelectorAll('button')].find(item => item.textContent.trim() === label);

test('P4 locks the first answer immediately, guards double advance, and starts fresh after navigating away', async () => {
  await mount();
  const page = host.querySelector('.hp-quiz-page');
  expect(page.querySelector('figure img').getAttribute('src')).toBe('/media/quiz-cover.png');
  await act(async () => button('Начать квиз →').click());
  expect(document.activeElement.textContent).toBe('Первый вопрос');
  const options = page.querySelectorAll('[role="group"] button');
  expect(page.querySelector('[role="status"]').textContent).toBe('');
  await act(async () => {
    options[0].click();
    options[1].click();
  });
  expect(options[0].dataset.outcome).toBe('wrong');
  expect(options[1].dataset.outcome).toBe('correct');
  expect([...options].every(option => option.disabled)).toBe(true);
  expect(page.querySelector('[role="status"]').textContent).toContain('Неверно');
  expect(page.querySelector('[role="status"] a').getAttribute('href')).toBe('/shows/example');
  expect(document.activeElement).toBe(button('Далее'));
  const next = button('Далее');
  await act(async () => { next.click(); next.click(); });
  expect(document.activeElement.textContent).toBe('Второй вопрос');
  expect(button('Показать результат').disabled).toBe(true);
  await act(async () => page.querySelectorAll('[role="group"] button')[1].click());
  expect(document.activeElement).toBe(button('Показать результат'));
  await act(async () => button('Показать результат').click());
  expect(document.activeElement.textContent).toBe('Результат квиза');
  expect(page.querySelector('.hp-quiz-ring').textContent).toBe('1из 250%');
  expect(page.querySelector('h2').textContent).toBe('Результат из API');
  const details = [...page.querySelectorAll('details')];
  expect(details.map(item => item.open)).toEqual([true, false]);
  expect(details.map(item => item.querySelectorAll('li').length)).toEqual([2, 2]);
  await act(async () => page.querySelector('a[href="/quizzes/improkom"]').click());
  expect(host.textContent).toContain('Импровизация. Команды');
  expect(host.querySelector('.hp-quiz-page')).toBeNull();
  await act(async () => button('Назад').click());
  expect(host.querySelector('.hp-quiz-page').dataset.screen).toBe('start');
});

test('classic uses the established quiz UI for the same slug', async () => {
  await mount('/quizzes/liga-gorodov?design=classic');
  expect(host.querySelector('.hp-quiz-page')).toBeNull();
  expect(host.textContent).toContain('Лига Городов');
});

test.each([
  [0, '0–4'],
  [12, '9–12'],
  [15, '13–15'],
])('raw score %i selects the correct score range', (expectedScore, expectedRange) => {
  const questions = Array.from({ length: 15 }, () => firstQuestion);
  const answers = questions.map((_, index) => index < expectedScore ? 1 : 0);
  const ranges = [
    { min_score: 0, max_score: 4, title: '0–4' }, { min_score: 5, max_score: 8, title: '5–8' },
    { min_score: 9, max_score: 12, title: '9–12' }, { min_score: 13, max_score: 15, title: '13–15' },
  ];
  const score = quizScore(questions, answers);
  expect(score).toBe(expectedScore);
  expect(quizResultForPoints(ranges, score).title).toBe(expectedRange);
});

test('shared scoring still accepts multiple choices in any order and normalizes text answers', () => {
  expect(isQuizAnswerCorrect({ type: 'text', correct_answer: 'Ответ' }, ' ответ ')).toBe(true);
  const multiple = { type: 'multiple', options: [{ correct: true }, { correct: false }, { correct: true }] };
  expect(isQuizAnswerCorrect(multiple, [2, 0])).toBe(true);
  expect(isQuizAnswerCorrect(multiple, [0])).toBe(false);
});
