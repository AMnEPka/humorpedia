import React, { act, useMemo } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom';
import { DesignPilotProvider, DesignPilotFrame, ThemeControl, useDesignPilot, usePageToc } from './DesignPilot';
import { THEME_STORAGE_KEY } from './pilotPreferences';
import Header from '../components/Header';
import publicApi from '../utils/api';
import { tocIcon } from './PageToc';
import { HeartHandshake } from 'lucide-react';
import fs from 'fs';
import path from 'path';

jest.mock('../utils/api', () => ({ __esModule: true, default: { getSectionNavigation: jest.fn(), searchAutocomplete: jest.fn() } }));

let host;
let root;
let osChange;
let darkDevice;

function Page({ toc = true }) {
  const pilot = useDesignPilot();
  const navigate = useNavigate();
  const location = useLocation();
  const items = useMemo(() => toc ? [{ id: 'biography', label: 'Биография', icon: 'person' }] : [], [toc]);
  usePageToc(items);
  return <>
    <output data-testid="theme">{pilot.theme}</output>
    <output data-testid="path">{location.pathname + location.search}</output>
    <ThemeControl />
    <button onClick={() => navigate('/news')}>Новости</button>
    <h2 id="biography">Биография</h2>
  </>;
}

async function render(path, toc = true, defaultEnabled = false) {
  await act(async () => root.render(<MemoryRouter initialEntries={[path]}>
    <DesignPilotProvider defaultEnabled={defaultEnabled}><DesignPilotFrame><Page toc={toc} /></DesignPilotFrame></DesignPilotProvider>
  </MemoryRouter>));
}

beforeEach(() => {
  publicApi.getSectionNavigation.mockResolvedValue({ data: { items: [] } });
  publicApi.searchAutocomplete.mockResolvedValue({ data: [] });
  localStorage.clear();
  sessionStorage.clear();
  darkDevice = true;
  window.matchMedia = jest.fn(() => ({
    get matches() { return darkDevice; },
    addEventListener: (_, callback) => { osChange = callback; },
    removeEventListener: jest.fn(),
  }));
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
  Element.prototype.scrollIntoView = jest.fn();
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
});

test('public design follows OS and remembers a manual theme without global dark class', async () => {
  await render('/people/karim?design=p4');
  expect(host.querySelector('.hp-p4')?.dataset.theme).toBe('dark');
  expect(sessionStorage.getItem('humorpedia.public-design')).toBeNull();
  expect(document.documentElement.classList.contains('dark')).toBe(false);
  darkDevice = false;
  await act(async () => osChange({ matches: false }));
  expect(host.querySelector('.hp-p4')?.dataset.theme).toBe('light');
  await act(async () => host.querySelector('button[aria-label="Включить тёмную тему"]').click());
  expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark');
  await act(async () => osChange({ matches: false }));
  expect(host.querySelector('.hp-p4')?.dataset.theme).toBe('dark');
  await act(async () => host.querySelector('button[aria-label="Включить светлую тему"]').click());
  expect(host.querySelector('.hp-p4')?.dataset.theme).toBe('light');
  expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('light');
});

test('public design is always enabled, including former opt-out URLs and saved choices', async () => {
  await render('/');
  expect(host.querySelector('.hp-p4')).not.toBeNull();
  sessionStorage.setItem('humorpedia.public-design', 'classic');
  await act(async () => root.unmount());
  root = createRoot(host);
  await render('/?design=off');
  expect(host.querySelector('.hp-p4')).not.toBeNull();
});

test('release design follows bare public URLs independently of stored preview choices', async () => {
  sessionStorage.setItem('humorpedia.public-design', 'classic');
  await render('/news', false, true);
  expect(host.querySelector('.hp-p4')).not.toBeNull();
  await act(async () => root.unmount());
  root = createRoot(host);
  await render('/news?design=classic', false, true);
  expect(host.querySelector('.hp-p4')).not.toBeNull();
  await act(async () => [...host.querySelectorAll('button')].find(button => button.textContent === 'Новости').click());
  expect(host.querySelector('.hp-p4')).not.toBeNull();
});

test('real TOC links focus their target and do not leak into a new route', async () => {
  await render('/people/karim?design=p4');
  expect(host.querySelector('.hp-p4-toc-title').textContent).toContain('Оглавление');
  expect(host.querySelector('.hp-p4-toc-title').textContent).not.toContain('На этой странице');
  const link = host.querySelector('.hp-p4-toc a');
  expect(link?.getAttribute('href')).toBe('#biography');
  await act(async () => link.click());
  expect(document.activeElement.id).toBe('biography');
  expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
  await act(async () => [...host.querySelectorAll('button')].find(button => button.textContent === 'Новости').click());
  expect(host.querySelector('.hp-p4-toc')).toBeNull();
});

test.each(['Личная жизнь', 'Семья', 'Семейная жизнь'])('%s uses the existing relationships icon', label => {
  expect(tocIcon({ label, icon: 'history' })).toBe(HeartHandshake);
});

test('pages without headings reserve no empty rail', async () => {
  await render('/?design=p4', false);
  expect(host.querySelector('.hp-p4-toc')).toBeNull();
  expect(host.querySelector('.hp-p4-body--with-toc')).toBeNull();
});

test('mobile TOC docks on reading and returns to its full entrance without losing its reserved space', async () => {
  await render('/people/karim?design=p4');
  const sentinel = host.querySelector('.hp-p4-toc-sentinel');
  const nav = host.querySelector('.hp-p4-toc');
  let scrollY = 0;
  Object.defineProperty(window, 'scrollY', { configurable: true, get: () => scrollY });
  sentinel.getBoundingClientRect = () => ({ top: 140 - scrollY });
  nav.getBoundingClientRect = () => ({ height: 250 });
  await act(async () => window.dispatchEvent(new Event('scroll')));
  scrollY = 120;
  await act(async () => window.dispatchEvent(new Event('scroll')));
  expect(host.querySelector('.hp-p4-toc-wrap--docked')).not.toBeNull();
  expect(host.querySelector('.hp-p4-toc-wrap').style.getPropertyValue('--hp-toc-height')).toBe('250px');
  scrollY = 0;
  await act(async () => window.dispatchEvent(new Event('scroll')));
  expect(host.querySelector('.hp-p4-toc-wrap--docked')).toBeNull();
});

test('pilot search is already available and reaches existing search results', async () => {
  await act(async () => root.render(<MemoryRouter initialEntries={['/?design=p4']}>
    <DesignPilotProvider><DesignPilotFrame header={<Header designPilot />}><Page toc={false} /></DesignPilotFrame></DesignPilotProvider>
  </MemoryRouter>));
  const input = host.querySelector('input[aria-label="Поиск по энциклопедии"]');
  expect(input).not.toBeNull();
  expect(input.form.querySelector('button[aria-label="Найти"]')).not.toBeNull();
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, 'Карим');
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => input.form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  expect(host.querySelector('[data-testid="path"]').textContent).toBe('/search?q=%D0%9A%D0%B0%D1%80%D0%B8%D0%BC');
});

test('header and footer reserve the logo ratio before its SVG has loaded', async () => {
  const svg = new DOMParser().parseFromString(fs.readFileSync(path.join(__dirname, '../../../public/design-p4/logo.svg'), 'utf8'), 'image/svg+xml');
  const [, , width, height] = svg.documentElement.getAttribute('viewBox').split(/\s+/).map(Number);
  await act(async () => root.render(<MemoryRouter>
    <DesignPilotProvider><DesignPilotFrame header={<Header />}><Page toc={false} /></DesignPilotFrame></DesignPilotProvider>
  </MemoryRouter>));
  const images = host.querySelectorAll('.hp-p4-logo img');
  expect(images).toHaveLength(2);
  for (const image of images) expect(Number(image.getAttribute('width')) / Number(image.getAttribute('height'))).toBeCloseTo(width / height, 2);
});
