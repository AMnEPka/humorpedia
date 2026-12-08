import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useNavigate } from 'react-router-dom';
import PilotTags from '../design-p4/PilotTags';
import { TeamTags } from '../design-p4/TeamProfile';
import { TagsCloudModule } from '@/components/SystemModules';
import ModuleRenderer from './ModuleRenderer';

jest.mock('../utils/api', () => ({ __esModule: true, default: {}, publicApi: {} }));

const tags = Array.from({ length: 9 }, (_, index) => `Тег ${index + 1}`);
const variants = [
  ['профиль', values => <TeamTags tags={values} />],
  ['карточка', values => <PilotTags tags={values} />],
  ['модуль tags', values => <ModuleRenderer module={{ type: 'tags', data: { tags: values } }} />],
  ...['badges', 'links', 'cloud'].map(style => [
    `tags_cloud ${style}`, values => <TagsCloudModule data={{ tags: values }} moduleData={{ style }} />,
  ]),
];

let host;
let root;
beforeEach(() => {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});
afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

test.each(variants)('%s раскрывается и сворачивается одной кнопкой с сохранением фокуса и ссылок', async (_name, renderTags) => {
  await act(async () => root.render(<MemoryRouter>{renderTags(tags)}</MemoryRouter>));
  const button = host.querySelector('button');
  expect(button).not.toBeNull();
  const list = document.getElementById(button.getAttribute('aria-controls'));
  expect(list).not.toBeNull();
  expect(list.dataset.expanded).toBe('false');
  expect(button.getAttribute('aria-expanded')).toBe('false');
  expect(host.querySelectorAll('button')).toHaveLength(1);
  expect([...host.querySelectorAll('a')].map(link => link.getAttribute('href')))
    .toEqual(tags.map(tag => `/tags/${encodeURIComponent(tag)}`));
  button.focus();
  await act(async () => button.click());
  expect(button.textContent).toContain('Свернуть теги');
  expect(button.getAttribute('aria-expanded')).toBe('true');
  expect(list.dataset.expanded).toBe('true');
  expect(document.activeElement).toBe(button);
  await act(async () => button.click());
  expect(button.textContent).toContain('Все теги');
  expect(list.dataset.expanded).toBe('false');
  expect(document.activeElement).toBe(button);
});

test.each(variants)('%s не добавляет управление для трёх тегов', async (_name, renderTags) => {
  await act(async () => root.render(<MemoryRouter>{renderTags(tags.slice(0, 3))}</MemoryRouter>));
  expect(host.querySelector('button')).toBeNull();
  expect(host.querySelectorAll('a')).toHaveLength(3);
});

test.each(variants)('%s предлагает управление для 4–7 тегов только на телефоне и для 8 на обеих ширинах', async (_name, renderTags) => {
  for (const count of [4, 7, 8]) {
    await act(async () => root.render(<MemoryRouter>{renderTags(tags.slice(0, count))}</MemoryRouter>));
    const button = host.querySelector('button');
    expect(Boolean(button.closest('.hp-tag-toggle--mobile'))).toBe(count <= 7);
  }
});

test('изменение страницы и списка возвращает свернутое состояние', async () => {
  let navigate;
  function Page({ values }) {
    navigate = useNavigate();
    return <PilotTags tags={values} />;
  }
  const render = values => root.render(<MemoryRouter><Page values={values} /></MemoryRouter>);
  await act(async () => render(tags));
  await act(async () => host.querySelector('button').click());
  await act(async () => navigate('/other-page'));
  expect(host.querySelector('button').getAttribute('aria-expanded')).toBe('false');
  await act(async () => host.querySelector('button').click());
  await act(async () => render([...tags, 'Другой тег']));
  expect(host.querySelector('button').getAttribute('aria-expanded')).toBe('false');
});

test('tags_cloud сохраняет заданный max_tags после раскрытия', async () => {
  await act(async () => root.render(<MemoryRouter>
    <TagsCloudModule data={{ tags }} moduleData={{ max_tags: 5 }} />
  </MemoryRouter>));
  expect(host.querySelectorAll('a')).toHaveLength(5);
  await act(async () => host.querySelector('button').click());
  expect(host.querySelectorAll('a')).toHaveLength(5);
  expect(host.textContent).not.toContain('Тег 6');
});
