import React, { act, useEffect } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useNavigate } from 'react-router-dom';
import { DesignPilotFrame, DesignPilotProvider } from '../design-p4/DesignPilot';
import ProfileAdSlot from '../design-p4/ProfileAdSlot';
import HeaderAdSlot from './HeaderAdSlot';
import { AdPreviewCatalogGrid } from './AdLayoutPreview';
import { PublicInlineAdSlot } from './PublicAdPlacements';
import { PublicPreviewProvider } from '../utils/previewMode';
import { connectPublicAds, publicAdsReady } from '../utils/adfinity';

const scriptSelector = 'script[src="https://cdn.adfinity.pro/code/humorpedia.ru/adfinity.js"]';
let host;
let root;
let browser;
let stop;
let width;
let bodyWidth;
let height;
let columns;
let navigate;
let media;
let originalWidth;
let originalHeight;
let originalBodyWidth;

function Navigation({ children }) { navigate = useNavigate(); return children; }
const cards = count => Array.from({ length: count }, (_, index) => <li key={index} data-card={index}><a href={`#${index}`}>{index}</a></li>);
const inline = () => host.querySelector('.hp-inline-ad-slot');
const rails = () => host.querySelectorAll('.hp-public-ad-rail');

beforeEach(() => {
  width = 1904;
  bodyWidth = 1904;
  height = 900;
  columns = 6;
  localStorage.clear();
  originalWidth = Object.getOwnPropertyDescriptor(document.documentElement, 'clientWidth');
  originalHeight = Object.getOwnPropertyDescriptor(document.documentElement, 'clientHeight');
  originalBodyWidth = Object.getOwnPropertyDescriptor(document.body, 'clientWidth');
  Object.defineProperty(document.documentElement, 'clientWidth', { configurable: true, get: () => width });
  Object.defineProperty(document.documentElement, 'clientHeight', { configurable: true, get: () => height });
  Object.defineProperty(document.body, 'clientWidth', { configurable: true, get: () => bodyWidth });
  media = new Map();
  browser = Object.assign(new EventTarget(), {
    document, localStorage,
    location: { origin: 'https://humorpedia.ru', hostname: 'humorpedia.ru', pathname: '/people', reload: jest.fn() },
    matchMedia: query => {
      if (!media.has(query)) {
        const target = new EventTarget();
        Object.defineProperty(target, 'matches', { get: () => query === '(min-width: 1024px)' ? width >= 1024
          : query === '(min-width: 1100px)' ? width >= 1100 : query === '(max-width: 900px)' ? width <= 900 : false });
        media.set(query, target);
      }
      return media.get(query);
    },
    getComputedStyle: () => ({ gridTemplateColumns: Array(columns).fill('180px').join(' ') }),
  });
  host = document.createElement('div');
  host.id = 'root';
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(async () => {
  stop?.();
  stop = undefined;
  await act(async () => root.unmount());
  host.remove();
  document.querySelector('#html-pilot-fallback')?.remove();
  document.head.querySelector(scriptSelector)?.remove();
  for (const [element, key, descriptor] of [[document.documentElement, 'clientWidth', originalWidth],
    [document.documentElement, 'clientHeight', originalHeight], [document.body, 'clientWidth', originalBodyWidth]]) {
    if (descriptor) Object.defineProperty(element, key, descriptor);
    else delete element[key];
  }
  localStorage.clear();
});

async function render(children, { path = '/people', preview = false } = {}) {
  browser.location.pathname = path;
  await act(async () => root.render(<MemoryRouter initialEntries={[path]}><Navigation>
    <PublicPreviewProvider enabled={preview} browserWindow={browser}><DesignPilotProvider>
      <DesignPilotFrame header={<header className="hp-p4-header" />} banner={<HeaderAdSlot framed />}>{children}</DesignPilotFrame>
    </DesignPilotProvider></PublicPreviewProvider>
  </Navigation></MemoryRouter>));
}

async function loadSdk() {
  await act(async () => {
    stop = connectPublicAds(browser);
    browser.adfinity = { launchBlock: jest.fn() };
    document.head.querySelector(scriptSelector).dispatchEvent(new Event('load'));
  });
}

const resize = () => act(async () => {
  browser.dispatchEvent(new Event('resize'));
  media.forEach(target => {
    const event = new Event('change');
    Object.defineProperty(event, 'matches', { value: target.matches });
    target.dispatchEvent(event);
  });
});

test('waits for a working SDK before adding the second strip or narrowing the frame', async () => {
  await render(<PublicInlineAdSlot />);
  const frame = host.querySelector('.hp-p4');
  expect(inline()).toBeNull();
  expect(rails()).toHaveLength(0);
  expect(frame.hasAttribute('data-hp-public-ad-rails')).toBe(false);
  await act(async () => { stop = connectPublicAds(browser); });
  expect(host.querySelector('.hp-header-ad-slot .adfinity_block_20909')).not.toBeNull();
  expect(inline()).toBeNull();
  await act(async () => document.head.querySelector(scriptSelector).dispatchEvent(new Event('load')));
  expect(publicAdsReady(browser)).toBe(false);
  expect(rails()).toHaveLength(0);
  expect(inline()).toBeNull();
});

test('keeps all new places collapsed on SDK failure and reconnect', async () => {
  await render(<AdPreviewCatalogGrid>{cards(15)}</AdPreviewCatalogGrid>);
  await act(async () => {
    stop = connectPublicAds(browser);
    document.head.querySelector(scriptSelector).dispatchEvent(new Event('error'));
  });
  width = bodyWidth = 2000;
  await resize();
  expect(inline()).toBeNull();
  expect(rails()).toHaveLength(0);
  expect(host.querySelector('.hp-public-ad-grid-row')).toBeNull();
  expect(host.querySelector('.hp-p4').style.getPropertyValue('--hp-public-ad-frame-width')).toBe('');
  stop();
  await act(async () => {
    browser.adfinity = { launchBlock: jest.fn() };
    stop = connectPublicAds(browser);
  });
  expect(publicAdsReady(browser)).toBe(false);
  expect(inline()).toBeNull();
});

test('uses the same responsive ID twice, preserving SDK replacement until the 1024px transition', async () => {
  width = bodyWidth = 1200;
  await render(<PublicInlineAdSlot />);
  await loadSdk();
  expect(host.querySelectorAll('.adfinity_block_20909')).toHaveLength(2);
  expect(browser.adfinity.launchBlock).not.toHaveBeenCalled();
  const slot = inline();
  const vendor = document.createElement('div');
  vendor.className = 'sdk-content';
  vendor.appendChild(document.createElement('iframe'));
  slot.firstChild.replaceWith(vendor);
  width = bodyWidth = 1100;
  await resize();
  await act(async () => navigate('/articles/test?source=catalog'));
  expect(inline()).toBe(slot);
  expect(inline().firstChild).toBe(vendor);
  width = bodyWidth = 1023;
  await resize();
  expect(host.querySelectorAll('.adfinity_block_20911')).toHaveLength(2);
  expect(inline().querySelector('iframe')).toBeNull();
  width = bodyWidth = 1024;
  await resize();
  expect(host.querySelectorAll('.adfinity_block_20909')).toHaveLength(2);
  expect(browser.adfinity.launchBlock).not.toHaveBeenCalled();
});

test('positions both fixed sidebars using usable width and preserves their SDK DOM on resize and SPA navigation', async () => {
  await render(<ProfileAdSlot />);
  expect(host.querySelector('.hp-profile-ad-slot')).not.toBeNull();
  await loadSdk();
  const frame = host.querySelector('.hp-p4');
  expect(rails()).toHaveLength(2);
  expect(host.querySelectorAll('.adfinity_block_20913')).toHaveLength(2);
  expect(host.querySelector('.hp-profile-ad-slot')).toBeNull();
  expect(frame.style.getPropertyValue('--hp-public-ad-frame-width')).toBe('1240px');
  const left = host.querySelector('[data-hp-ad-rail="left"]');
  const right = host.querySelector('[data-hp-ad-rail="right"]');
  expect(left.style.left).toBe('16px');
  expect(right.style.left).toBe('1588px');
  expect(left.style.top).toBe('300px');
  const vendor = document.createElement('div');
  vendor.appendChild(document.createElement('iframe'));
  left.firstChild.replaceWith(vendor);
  width = 2000;
  bodyWidth = 1985;
  await resize();
  await act(async () => navigate('/kvn/teams/team'));
  expect(host.querySelector('[data-hp-ad-rail="left"]')).toBe(left);
  expect(host.querySelector('[data-hp-ad-rail="right"]')).toBe(right);
  expect(left.firstChild).toBe(vendor);
  expect(frame.style.getPropertyValue('--hp-public-ad-frame-width')).toBe('1280px');
  bodyWidth = 1903;
  await resize();
  expect(rails()).toHaveLength(0);
  expect(host.querySelector('.hp-profile-ad-slot .adfinity_block_20913')).not.toBeNull();
  expect(frame.hasAttribute('data-hp-public-ad-rails')).toBe(false);
  bodyWidth = 1904;
  height = 479;
  await resize();
  expect(rails()).toHaveLength(0);
  height = 480;
  await resize();
  expect(rails()).toHaveLength(2);
  expect(host.querySelector('.hp-profile-ad-slot')).toBeNull();
  expect(browser.adfinity.launchBlock).not.toHaveBeenCalled();
});

test('uses the permanent React header when the native fallback contains an earlier header', async () => {
  const native = document.createElement('div');
  native.id = 'html-pilot-fallback';
  const nativeHeader = document.createElement('header');
  nativeHeader.className = 'hp-p4-header';
  nativeHeader.getBoundingClientRect = () => ({ bottom: 20 });
  native.appendChild(nativeHeader);
  document.body.prepend(native);
  height = 480;
  await render(<ProfileAdSlot />);
  const header = host.querySelector('.hp-p4-header');
  header.getBoundingClientRect = () => ({ bottom: 140 });
  await loadSdk();
  expect(host.querySelector('[data-hp-ad-rail="left"]').style.top).toBe('156px');
  native.remove();
  await resize();
  expect(host.querySelector('[data-hp-ad-rail="left"]').style.top).toBe('156px');
  expect(host.querySelector('.hp-profile-ad-slot')).toBeNull();
});

test('inserts after two complete catalog rows and preserves cards and the loaded iframe during reflow', async () => {
  const mounted = jest.fn();
  function Card({ index }) { useEffect(() => { mounted(index); }, [index]); return <li data-card={index}>{index}</li>; }
  await render(<AdPreviewCatalogGrid>{Array.from({ length: 15 }, (_, index) => <Card key={index} index={index} />)}</AdPreviewCatalogGrid>);
  const firstCard = host.querySelector('[data-card]');
  await loadSdk();
  const list = host.querySelector('ul');
  const row = host.querySelector('.hp-public-ad-grid-row');
  expect([...list.children].indexOf(row)).toBe(12);
  const vendor = document.createElement('div');
  vendor.appendChild(document.createElement('iframe'));
  inline().firstChild.replaceWith(vendor);
  columns = 4;
  await resize();
  expect(host.querySelector('.hp-public-ad-grid-row')).toBe(row);
  expect([...list.children].indexOf(row)).toBe(12);
  expect(inline().firstChild).toBe(vendor);
  expect(host.querySelector('[data-card]')).toBe(firstCard);
  expect(mounted).toHaveBeenCalledTimes(15);
  expect([...list.querySelectorAll('[data-card]')].map(card => Number(card.dataset.card))).toEqual(Array.from({ length: 15 }, (_, index) => index));
});

test('omits a catalog slot without a card following two rows, and adds it when fewer columns provide continuation', async () => {
  await render(<AdPreviewCatalogGrid>{cards(12)}</AdPreviewCatalogGrid>);
  await loadSdk();
  const firstCard = host.querySelector('[data-card]');
  expect(inline()).toBeNull();
  columns = 4;
  await resize();
  expect([...host.querySelector('ul').children].indexOf(host.querySelector('.hp-public-ad-grid-row'))).toBe(8);
  columns = 6;
  await resize();
  expect(inline()).toBeNull();
  expect(host.querySelector('[data-card]')).toBe(firstCard);
});

test('removes the new places and frame reservation when the SDK fails after becoming ready', async () => {
  await render(<PublicInlineAdSlot />);
  await loadSdk();
  await act(async () => document.head.querySelector(scriptSelector).dispatchEvent(new Event('error')));
  expect(inline()).toBeNull();
  expect(rails()).toHaveLength(0);
  expect(host.querySelector('.hp-p4').hasAttribute('data-hp-public-ad-rails')).toBe(false);
});

test.each(['/admin/login', '/preview/people/test', '/%61dmin/login', '/manager/', '/editor/people/test'])('keeps new places out of excluded routes: %s', async path => {
  await render(<PublicInlineAdSlot />);
  await loadSdk();
  await act(async () => navigate(path));
  expect(inline()).toBeNull();
  expect(rails()).toHaveLength(0);
});

test('keeps new places out of an inherited editorial preview even when the document SDK is ready', async () => {
  await render(<PublicInlineAdSlot />, { preview: true });
  await loadSdk();
  expect(inline()).toBeNull();
  expect(rails()).toHaveLength(0);
});

test('leaves a loopback document and an admin session without production places', async () => {
  browser.location.origin = 'http://localhost:3000';
  browser.location.hostname = 'localhost';
  await render(<PublicInlineAdSlot />);
  expect(connectPublicAds(browser)).toBeUndefined();
  expect(document.head.querySelector(scriptSelector)).toBeNull();
  browser.location.origin = 'https://humorpedia.ru';
  browser.location.hostname = 'humorpedia.ru';
  localStorage.setItem('admin_token', 'editor-session');
  await render(<PublicInlineAdSlot />);
  expect(connectPublicAds(browser)).toBeUndefined();
  expect(inline()).toBeNull();
  expect(rails()).toHaveLength(0);
});
