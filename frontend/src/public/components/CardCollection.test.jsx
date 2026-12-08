import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import CardCollection from './CardCollection';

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

test('показывает статичные вкладки и группы карточек, не делает ложные и опасные ссылки', async () => {
  const data = { tabs: [
    { id: 'vl', title: 'Высшая лига', groups: [{ title: 'Состав', cards: [
      { name: 'Команда с адресом', image: '/media/team.jpg', url: '/kvn/teams/team' },
      { name: 'Карточка без адреса', image: '', url: '#' },
      { name: 'Опасный адрес', image: '', url: 'javascript:alert(1)' },
    ] }] },
    { id: 'other', title: 'Другие команды', groups: [{ title: 'Участники', cards: [{ name: 'Команда 2', image: '', url: 'data:text/html,bad' }] }] },
  ] };
  await act(async () => { root.render(<CardCollection data={data} />); });

  expect(container.textContent).toContain('Высшая лига');
  expect(container.textContent).toContain('Состав');
  expect(container.querySelector('a[href="/kvn/teams/team"]')?.textContent).toContain('Команда с адресом');
  expect(container.textContent).toContain('Карточка без адреса');
  expect(container.querySelector('a[href="#"]')).toBeNull();
  expect(container.querySelector('a[href^="javascript:"]')).toBeNull();
  expect(container.querySelector('a[href^="data:"]')).toBeNull();
  expect(container.querySelector('img[src="/media/team.jpg"]')).not.toBeNull();

  const tab = [...container.querySelectorAll('button')].find(button => button.textContent === 'Другие команды');
  await act(async () => { tab.click(); });
  expect(container.textContent).toContain('Участники');
  expect(container.textContent).toContain('Команда 2');

  await act(async () => { tab.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true })); });
  expect(container.querySelector('[role="tab"][aria-selected="true"]')?.textContent).toBe('Высшая лига');
});

test.each(['java\nscript:alert(1)', 'java\tscript:alert(1)', '\\\\evil.example/x'])('не создаёт ссылку из обфусцированного адреса %s', async url => {
  await act(async () => root.render(<CardCollection data={{ tabs: [{ id: 't', title: 'T', groups: [{ cards: [{ name: 'A', url }] }] }] }} />));
  expect(container.querySelector('a')).toBeNull();
});
