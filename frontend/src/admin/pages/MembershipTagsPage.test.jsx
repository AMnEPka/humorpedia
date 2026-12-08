import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import MembershipTagsPage from './MembershipTagsPage';
import { contentApi } from '../utils/api';

jest.mock('../utils/api', () => ({
  contentApi: { listMembershipTagReviews: jest.fn(), reviewMembershipTag: jest.fn() },
  getErrorMessage: (_error, fallback) => fallback,
}));

const pending = {
  membership: { _id: 'a', person_name: 'Анна Иванова', roles: ['капитан'] },
  team: { id: 'team-a', name: 'Первая команда' },
  reason: 'ambiguous_name',
  review_token: 'revision-a',
  related: [{ membership_id: 'b', team_id: 'team-b', team_name: 'Вторая команда', tag_name: 'Анна Иванова' }],
};
let container;
let root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  contentApi.listMembershipTagReviews.mockResolvedValue({ data: { items: [pending], total: 1 } });
  contentApi.reviewMembershipTag.mockResolvedValue({ data: {} });
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  jest.resetAllMocks();
});

async function renderPage() {
  await act(async () => { root.render(<MemoryRouter><MembershipTagsPage /></MemoryRouter>); });
}

test.each(['Анна Иванова', 'Анна Иванова (Первая команда)'])('сохраняет выбранный редактором тег «%s» для одной записи состава', async tag => {
  await renderPage();
  expect(contentApi.listMembershipTagReviews).toHaveBeenCalledWith({ q: '', status: 'pending', skip: 0, limit: 25 });
  const card = container.querySelector('article');
  expect(card.querySelector('a[href="/admin/teams/team-b"]').textContent).toBe('Вторая команда');
  const input = card.querySelector('input');
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, tag);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => { card.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })); });
  expect(contentApi.reviewMembershipTag).toHaveBeenCalledTimes(1);
  expect(contentApi.reviewMembershipTag).toHaveBeenCalledWith('a', { action: 'assign', tag, review_token: 'revision-a' });
  expect(container.textContent).toContain('Решение сохранено.');
});

test('конфликт версии обновляет очередь и не показывает подтверждение сохранения', async () => {
  contentApi.reviewMembershipTag.mockRejectedValueOnce({ response: { status: 409 } });
  await renderPage();
  await act(async () => { container.querySelector('article form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })); });
  expect(contentApi.listMembershipTagReviews).toHaveBeenCalledTimes(2);
  expect(container.querySelector('[role="alert"]')).not.toBeNull();
  expect(container.textContent).not.toContain('Решение сохранено.');
});
