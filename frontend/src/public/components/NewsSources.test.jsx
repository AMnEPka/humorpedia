import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import NewsSources from './NewsSources';
import { newsSourceError, publicNewsSources } from '../../utils/newsSources';

let host;
let root;
beforeEach(() => { host = document.createElement('div'); document.body.appendChild(host); root = createRoot(host); });
afterEach(async () => { await act(async () => root.unmount()); host.remove(); });
const source = { title: 'Официальная публикация', url: 'https://example.org?a=1&b=2' };

test.each(['javascript:alert(1)', '/local', '//example.org', 'https:example.org', 'https:///example.org', 'https://@example.org', 'https://user:pass@example.org', 'https://example.org:99999', 'https://example.org/a b'])('rejects invalid source URL %s', url => {
  expect(newsSourceError({ title: 'Название', url })).not.toBe('');
  expect(publicNewsSources([{ title: 'Название', url }])).toEqual([]);
});

test('valid source URLs retain their exact spelling', () => {
  expect(publicNewsSources([source])).toEqual([source]);
  expect(publicNewsSources([{ ...source, url: 'https://example.org' }])[0].url).toBe('https://example.org');
});

test('no sources renders nothing and one source is a direct link with its title accessible', async () => {
  await act(async () => root.render(<NewsSources sources={[]} />));
  expect(host.innerHTML).toBe('');
  await act(async () => root.render(<NewsSources sources={[source]} />));
  expect(host.querySelector('details')).toBeNull();
  const link = host.querySelector('a');
  expect(link.textContent).toBe('Источник');
  expect(link.title).toBe(source.title);
  expect(link.getAttribute('aria-label')).toBe(`Источник: ${source.title}`);
  expect(link.getAttribute('href')).toBe(source.url);
  expect(link.target).toBe('_blank');
  expect(link.rel).toBe('noopener noreferrer');
});

test('multiple sources use a closed native disclosure with escaped one-per-line link titles', async () => {
  await act(async () => root.render(<NewsSources sources={[source, { title: '<img src=x onerror=bad()>', url: 'http://example.net' }]} />));
  const details = host.querySelector('details');
  expect(details.open).toBe(false);
  expect(details.querySelector('summary').textContent).toBe('Источники (2)');
  expect([...details.querySelectorAll('a')].map(link => link.textContent)).toEqual([source.title, '<img src=x onerror=bad()>']);
  expect(details.querySelector('img')).toBeNull();
  expect([...details.querySelectorAll('a')].every(link => link.rel === 'noopener noreferrer' && link.target === '_blank')).toBe(true);
});
