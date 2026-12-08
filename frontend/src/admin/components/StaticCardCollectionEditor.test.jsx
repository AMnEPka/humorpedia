import React, { act, useState } from 'react';
import { createRoot } from 'react-dom/client';
import StaticCardCollectionEditor from './StaticCardCollectionEditor';

const initialData = {
  layout_hint: 'preserve-root',
  tabs: [
    {
      id: 'tab-one', title: 'Первая вкладка', custom_tab: 'keep-tab',
      groups: [
        { title: 'Первая группа', custom_group: 'keep-group-a', cards: [{ name: 'Карточка A', image: '/a.jpg', url: '/a', custom_card: 'keep-card-a' }] },
        { title: 'Вторая группа', custom_group: 'keep-group-b', cards: [{ name: 'Карточка B', image: '/b.jpg', url: '/b', custom_card: 'keep-card-b' }] },
      ],
    },
    { id: 'tab-two', title: 'Вторая вкладка', custom_tab: 'keep-tab-two', groups: [{ title: 'Третья группа', cards: [{ name: 'Карточка C', image: '', url: '' }] }] },
  ],
};

let host;
let root;
let cryptoDescriptor;

beforeEach(() => {
  cryptoDescriptor = Object.getOwnPropertyDescriptor(globalThis, 'crypto');
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  jest.restoreAllMocks();
  if (cryptoDescriptor) Object.defineProperty(globalThis, 'crypto', cryptoDescriptor);
  else delete globalThis.crypto;
});

function changeValue(element, value) {
  const prototype = element instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(prototype, 'value').set.call(element, value);
  element.dispatchEvent(new Event('input', { bubbles: true }));
  if (element instanceof HTMLSelectElement) element.dispatchEvent(new Event('change', { bubbles: true }));
}

async function renderEditor(onChange = jest.fn()) {
  await act(async () => { root.render(<StaticCardCollectionEditor data={initialData} onChange={onChange} />); });
  return onChange;
}

test('правка карточки сохраняет соседние группы и неизвестные поля', async () => {
  const onChange = await renderEditor();
  const group = host.querySelector('[aria-label="Группа"]');
  await act(async () => changeValue(group, '1'));

  const name = host.querySelector('[aria-label="Название карточки 1"]');
  await act(async () => changeValue(name, 'Карточка B исправлена'));

  const result = onChange.mock.calls.at(-1)[0];
  expect(result.layout_hint).toBe('preserve-root');
  expect(result.tabs[0].custom_tab).toBe('keep-tab');
  expect(result.tabs[0].groups[0]).toEqual(initialData.tabs[0].groups[0]);
  expect(result.tabs[0].groups[1].custom_group).toBe('keep-group-b');
  expect(result.tabs[0].groups[1].cards[0]).toEqual({ ...initialData.tabs[0].groups[1].cards[0], name: 'Карточка B исправлена' });
  expect(result.tabs[1]).toEqual(initialData.tabs[1]);
});

test('выбор вкладки и группы показывает их данные, не меняя сохранённую структуру', async () => {
  const onChange = await renderEditor();
  await act(async () => changeValue(host.querySelector('[aria-label="Вкладка"]'), '1'));
  expect(host.querySelector('[aria-label="Название вкладки"]').value).toBe('Вторая вкладка');
  expect(host.querySelector('[aria-label="Название группы"]').value).toBe('Третья группа');
  expect(host.querySelector('[aria-label="Название карточки 1"]').value).toBe('Карточка C');

  await act(async () => changeValue(host.querySelector('[aria-label="Вкладка"]'), '0'));
  await act(async () => changeValue(host.querySelector('[aria-label="Группа"]'), '1'));
  expect(host.querySelector('[aria-label="Название вкладки"]').value).toBe('Первая вкладка');
  expect(host.querySelector('[aria-label="Название группы"]').value).toBe('Вторая группа');
  expect(host.querySelector('[aria-label="Название карточки 1"]').value).toBe('Карточка B');
  expect(onChange).not.toHaveBeenCalled();
});

test('добавляет вкладку с устойчивым crypto id и после удаления оставляет выбранный индекс допустимым', async () => {
  const initialDataForHarness = { tabs: [{ id: 'one', title: 'Одна', groups: [] }, { id: 'two', title: 'Две', groups: [] }] };
  function Harness() {
    const [data, setData] = useState(initialDataForHarness);
    return <StaticCardCollectionEditor data={data} onChange={setData} />;
  }
  const randomUUID = jest.fn().mockReturnValue('new-tab-id');
  Object.defineProperty(globalThis, 'crypto', { configurable: true, value: { randomUUID } });
  await act(async () => { root.render(<Harness />); });
  const add = [...host.querySelectorAll('button')].find(button => button.textContent === 'Добавить вкладку');
  await act(async () => add.click());
  expect(randomUUID).toHaveBeenCalledTimes(1);
  expect(host.querySelector('[aria-label="Вкладка"] option:last-child').value).toBe('2');
  expect(host.querySelector('[aria-label="Название вкладки"]').value).toBe('Новая вкладка');

  const remove = [...host.querySelectorAll('button')].find(button => button.textContent === 'Удалить вкладку');
  await act(async () => remove.click());
  expect(host.querySelector('[aria-label="Вкладка"]').value).toBe('1');
  expect(host.querySelector('[aria-label="Название вкладки"]').value).toBe('Две');
});
