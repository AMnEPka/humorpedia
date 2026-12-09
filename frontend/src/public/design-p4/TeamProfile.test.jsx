import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { ProfilePortrait } from './TeamProfile';

jest.mock('../hooks/useRating', () => ({ __esModule: true, default: jest.fn() }));

const cover = '/uploads/cover.jpg';
const second = { url: '/uploads/second.jpg', alt: 'Команда в финале' };
const third = { url: '/uploads/third.jpg', alt: 'Команда на фестивале' };
const fallback = '/media/imported/images/pattern/1.jpg';

let host;
let root;

beforeEach(() => {
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
});

function renderPortrait(props = {}) {
  act(() => root.render(<ProfilePortrait source={cover} fallback={fallback} alt="Команда" {...props} />));
}

function button(label) {
  return host.querySelector(`button[aria-label="${label}"]`);
}

function currentSource() {
  return host.querySelector('figure img').getAttribute('src');
}

it('renders a single photo without carousel controls', () => {
  renderPortrait();
  expect(currentSource()).toBe(cover);
  expect(host.querySelector('button')).toBeNull();
});

it('shows a single additional photo without controls if the cover is a placeholder', () => {
  renderPortrait({ source: fallback, additionalPhotos: [second] });
  expect(currentSource()).toBe(second.url);
  expect(host.querySelector('button')).toBeNull();
});

it('cycles through two photos in either direction', () => {
  renderPortrait({ additionalPhotos: [second] });
  expect(currentSource()).toBe(cover);
  act(() => button('Предыдущая фотография').click());
  expect(currentSource()).toBe(second.url);
  act(() => button('Следующая фотография').click());
  expect(currentSource()).toBe(cover);
});

it('shows one slide at a time and keeps navigation available for all three photos', () => {
  renderPortrait({ additionalPhotos: [second, third] });
  const next = button('Следующая фотография');
  act(() => next.click());
  expect(currentSource()).toBe(second.url);
  expect(host.querySelector('figure [aria-live="polite"]').textContent).toBe('2 из 3');
  act(() => next.click());
  expect(currentSource()).toBe(third.url);
  expect(host.querySelectorAll('figure img')).toHaveLength(1);
  act(() => next.click());
  expect(currentSource()).toBe(cover);
});
