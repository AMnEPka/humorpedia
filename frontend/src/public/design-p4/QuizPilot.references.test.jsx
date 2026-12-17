import { act, StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes, useNavigate } from 'react-router-dom';
import QuizPilot from './QuizPilot';
import { publicApi } from '../utils/api';

jest.mock('./TeamProfile', () => ({ TeamTags: () => null }));
jest.mock('../utils/api', () => ({ publicApi: { getQuizzes: jest.fn() } }));
jest.mock('../utils/share', () => ({ sharePage: jest.fn() }));

const quiz = { slug: 'reference-quiz', title: 'Квиз со ссылками' };
const questions = [1, 2].map(id => ({ id, type: 'single', question: `Вопрос ${id}`,
  options: [{ text: 'Нет', correct: false }, { text: 'Да', correct: true }],
  success_explanation: 'Верное пояснение', error_explanation: 'Пояснение ошибки',
  reference: { href: `/people/person-${id}`, title: `Материал ${id}` },
}));
let host;
let root;

beforeEach(() => {
  sessionStorage.clear();
  host = document.createElement('div'); document.body.append(host); root = createRoot(host);
  publicApi.getQuizzes.mockResolvedValue({ data: { items: [] } });
});
afterEach(async () => { await act(async () => root.unmount()); host.remove(); });

function Harness({ items }) {
  const navigate = useNavigate();
  return <>
    <button onClick={() => navigate('/articles/material')}>Открыть в текущей</button>
    <button onClick={() => navigate(-1)}>Назад</button>
    <button onClick={() => navigate('/quizzes/reference-quiz')}>Открыть заново</button>
    <Routes>
      <Route path="/quizzes/:slug" element={<QuizPilot quiz={quiz} questions={items} results={[]} />} />
      <Route path="/articles/material" element={<p>Материал энциклопедии</p>} />
    </Routes>
  </>;
}

async function mount(items = questions) {
  await act(async () => root.render(<MemoryRouter initialEntries={[{ pathname: '/quizzes/reference-quiz', key: 'quiz-reference-entry' }]}>
    <StrictMode><Harness items={items} /></StrictMode>
  </MemoryRouter>));
}
const button = text => [...host.querySelectorAll('button')].find(node => node.textContent.trim() === text);
const click = async node => act(async () => node.click());
async function followReference(index) {
  const link = host.querySelector(`[data-quiz-reference="${index}"]`);
  link.addEventListener('click', event => event.preventDefault());
  await click(link);
  await click(button('Открыть в текущей'));
}

test('ссылки отсутствуют до ответа, затем открываются отдельно и Back сохраняет текущий ответ', async () => {
  await mount();
  expect(host.querySelector('[data-quiz-reference]')).toBeNull();
  await click(button('Начать квиз →'));
  expect(host.querySelector('[data-quiz-reference]')).toBeNull();
  await click(host.querySelectorAll('.hp-quiz-answer')[1]);
  const link = host.querySelector('[data-quiz-reference="0"]');
  expect(link.getAttribute('href')).toBe('/people/person-1');
  expect(link.target).toBe('_blank');
  expect(link.rel).toBe('noopener noreferrer');
  expect(link.getAttribute('aria-label')).toContain('новой вкладке');
  await followReference(0);
  expect(host.querySelector('.hp-quiz-page')).toBeNull();
  await click(button('Назад'));
  expect(host.querySelector('#quiz-question-title').textContent).toBe('Вопрос 1');
  expect(host.querySelector('[role="status"]').textContent).toContain('Верно');
  expect([...host.querySelectorAll('.hp-quiz-answer')].every(node => node.disabled)).toBe(true);
  expect(button('Далее').disabled).toBe(false);
  expect(document.activeElement.getAttribute('data-quiz-reference')).toBe('0');
  await click(button('Далее'));
  expect(host.querySelector('progress').value).toBe(2);
});

test('при возврате фокус ждёт появления интерактивного квиза поверх серверной страницы', async () => {
  host.id = 'root';
  await mount();
  await click(button('Начать квиз →'));
  await click(host.querySelectorAll('.hp-quiz-answer')[1]);
  await followReference(0);
  host.hidden = true;
  await click(button('Назад'));
  const link = host.querySelector('[data-quiz-reference="0"]');
  expect(link).not.toBeNull();
  expect(document.activeElement).not.toBe(link);
  await act(async () => { host.hidden = false; });
  expect(document.activeElement).toBe(link);
  await click(button('Далее'));
  expect(host.querySelector('progress').value).toBe(2);
});

test('новое открытие того же квиза начинает заново и не подхватывает предыдущую попытку', async () => {
  await mount(); await click(button('Начать квиз →')); await click(host.querySelectorAll('.hp-quiz-answer')[0]);
  await followReference(0);
  await click(button('Открыть заново'));
  expect(host.querySelector('.hp-quiz-page').dataset.screen).toBe('start');
  expect(host.querySelector('[data-quiz-reference]')).toBeNull();
});

test('итоги, баллы и раскрытый разбор возвращаются к тому же вопросу', async () => {
  await mount(); await click(button('Начать квиз →')); await click(host.querySelectorAll('.hp-quiz-answer')[1]);
  await click(button('Далее')); await click(host.querySelectorAll('.hp-quiz-answer')[0]);
  await click(button('Показать результат'));
  expect(host.querySelector('.hp-quiz-ring').textContent).toBe('1из 250%');
  const details = host.querySelectorAll('details');
  await act(async () => { details[1].open = true; details[1].dispatchEvent(new Event('toggle')); });
  expect(details[1].open).toBe(true);
  await followReference(1); await click(button('Назад'));
  expect(host.querySelector('.hp-quiz-page').dataset.screen).toBe('result');
  expect(host.querySelector('.hp-quiz-ring').textContent).toBe('1из 250%');
  expect(host.querySelectorAll('details')[1].open).toBe(true);
  expect(document.activeElement.getAttribute('data-quiz-reference')).toBe('1');
  await click(button('Пройти ещё раз'));
  expect(host.querySelector('.hp-quiz-page').dataset.screen).toBe('start');
});

test('опасная reference не создаёт ссылку после ответа', async () => {
  await mount([{ ...questions[0], reference: { href: '//evil.example', title: 'Нельзя' } }]);
  await click(button('Начать квиз →')); await click(host.querySelectorAll('.hp-quiz-answer')[1]);
  expect(host.querySelector('[data-quiz-reference]')).toBeNull();
});

test('текстовый ответ после Back остаётся в readonly-поле и не отправляется повторно', async () => {
  await mount([{ id: 'text', type: 'text', question: 'Введите ответ', correct_answer: 'Ответ',
    reference: { href: '/articles/material', title: 'Материал' } }]);
  await click(button('Начать квиз →'));
  const input = host.querySelector('input');
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, 'Ответ');
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await click(button('Проверить ответ')); await followReference(0); await click(button('Назад'));
  expect(host.querySelector('input').value).toBe('Ответ');
  expect(host.querySelector('input').readOnly).toBe(true);
  expect(button('Проверить ответ')).toBeUndefined();
  await click(button('Показать результат'));
  expect(host.querySelector('.hp-quiz-ring').textContent).toBe('1из 1100%');
});
