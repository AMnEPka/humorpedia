import React, { act, useEffect } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import { AdPreviewCatalogGrid } from './AdLayoutPreview';
import HeaderAdSlot from './HeaderAdSlot';
import { DesignPilotFrame, DesignPilotProvider } from '../design-p4/DesignPilot';
import ProfileAdSlot from '../design-p4/ProfileAdSlot';
import { PublicPreviewProvider } from '../utils/previewMode';

let host;
let root;
let browser;
let width;
let height;
let columns;
let observers;
const originalOptIn = process.env.REACT_APP_AD_LAYOUT_PREVIEW;

beforeEach(() => {
  process.env.REACT_APP_AD_LAYOUT_PREVIEW = 'true';
  localStorage.clear();
  width = 1904;
  height = 900;
  columns = 6;
  observers = [];
  browser = Object.assign(new EventTarget(), {
    document: { documentElement: { get clientWidth() { return width; }, get clientHeight() { return height; } } },
    location: { hostname: 'localhost', pathname: '/people' }, localStorage,
    matchMedia: () => ({ matches: true, addEventListener() {}, removeEventListener() {} }),
    getComputedStyle: () => ({ gridTemplateColumns: Array(columns).fill('180px').join(' ') }),
    ResizeObserver: class {
      constructor(callback) { this.callback = callback; this.disconnect = jest.fn(); observers.push(this); }
      observe() {}
    },
  });
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
  localStorage.clear();
  if (originalOptIn === undefined) delete process.env.REACT_APP_AD_LAYOUT_PREVIEW;
  else process.env.REACT_APP_AD_LAYOUT_PREVIEW = originalOptIn;
});

async function render(children, { preview = false, path = '/people' } = {}) {
  await act(async () => root.render(<MemoryRouter initialEntries={[path]}>
    <PublicPreviewProvider enabled={preview} browserWindow={browser}>
      <DesignPilotProvider>{children}</DesignPilotProvider>
    </PublicPreviewProvider>
  </MemoryRouter>));
}

const cards = count => Array.from({ length: count }, (_, index) => <li key={index} data-card={index}>Карточка {index}</li>);
const inline = () => host.querySelector('[data-hp-ad-preview="inline"]');
const resize = () => act(async () => browser.dispatchEvent(new Event('resize')));

test('puts one full-width slot after two complete rows and keeps every card in order on resize', async () => {
  await render(<AdPreviewCatalogGrid className="hp-p4-catalog-grid">{cards(15)}</AdPreviewCatalogGrid>);
  const list = host.querySelector('ul');
  const firstCard = list.firstElementChild;
  expect([...list.children].indexOf(inline().parentElement)).toBe(12);
  columns = 4;
  await resize();
  expect([...list.children].indexOf(inline().parentElement)).toBe(8);
  expect(list.firstElementChild).toBe(firstCard);
  columns = 2;
  await act(async () => observers[0].callback());
  expect([...list.children].indexOf(inline().parentElement)).toBe(4);
  expect([...list.querySelectorAll('[data-card]')].map(card => Number(card.dataset.card))).toEqual(Array.from({ length: 15 }, (_, index) => index));
  expect(list.querySelectorAll('.hp-ad-preview-grid-row')).toHaveLength(1);
});

test('omits the slot when two rows have no continuation, preserves card nodes as it appears or disappears', async () => {
  await render(<AdPreviewCatalogGrid>{cards(12)}</AdPreviewCatalogGrid>);
  const firstCard = host.querySelector('[data-card]');
  expect(inline()).toBeNull();
  columns = 3;
  await resize();
  expect(inline()).not.toBeNull();
  expect(host.querySelector('[data-card]')).toBe(firstCard);
  columns = 6;
  await resize();
  expect(inline()).toBeNull();
  expect(host.querySelector('[data-card]')).toBe(firstCard);
});

test('keeps existing cards mounted while the inserted slot moves', async () => {
  const mounted = jest.fn();
  function Card({ index }) { useEffect(() => { mounted(index); }, [index]); return <li>{index}</li>; }
  await render(<AdPreviewCatalogGrid>{Array.from({ length: 15 }, (_, index) => <Card key={index} index={index} />)}</AdPreviewCatalogGrid>);
  expect(mounted).toHaveBeenCalledTimes(15);
  columns = 3;
  await resize();
  expect(mounted).toHaveBeenCalledTimes(15);
});

test('uses usable document width for both fields, hides them together, and restores the ordinary frame', async () => {
  await render(<DesignPilotFrame header={<header className="hp-p4-header" />} banner={<HeaderAdSlot framed />}>Текст</DesignPilotFrame>);
  const frame = host.querySelector('.hp-p4');
  expect(host.querySelectorAll('.hp-ad-preview-rail')).toHaveLength(2);
  expect(frame.style.getPropertyValue('--hp-ad-preview-frame-width')).toBe('1240px');
  expect(host.querySelector('[data-hp-ad-preview="left"]').style.left).toBe('16px');
  expect(host.querySelector('[data-hp-ad-preview="header"]')).not.toBeNull();
  expect(host.querySelector('[data-hp-header-ad-host]')).toBeNull();
  width = 1903;
  await resize();
  expect(host.querySelectorAll('.hp-ad-preview-rail')).toHaveLength(0);
  expect(frame.hasAttribute('data-hp-ad-preview-rails')).toBe(false);
  expect(frame.style.getPropertyValue('--hp-ad-preview-frame-width')).toBe('');
  width = 1944;
  height = 479;
  await resize();
  expect(host.querySelectorAll('.hp-ad-preview-rail')).toHaveLength(0);
  height = 480;
  await resize();
  expect(host.querySelectorAll('.hp-ad-preview-rail')).toHaveLength(2);
  expect(frame.style.getPropertyValue('--hp-ad-preview-frame-width')).toBe('1280px');
});

test('suppresses the internal profile slot only while the local external fields fit', async () => {
  await render(<ProfileAdSlot />);
  expect(host.querySelector('.hp-profile-ad-slot')).toBeNull();
  width = 1903;
  await resize();
  expect(host.querySelector('.hp-profile-ad-slot')).not.toBeNull();
  width = 1904;
  await resize();
  expect(host.querySelector('.hp-profile-ad-slot')).toBeNull();
});

test('external fields and the internal profile slot share the width excluding a stable scrollbar gutter', async () => {
  width = 1920;
  let bodyWidth = 1905;
  browser.document.body = { get clientWidth() { return bodyWidth; } };
  await render(<DesignPilotFrame><ProfileAdSlot /></DesignPilotFrame>);
  expect(host.querySelectorAll('.hp-ad-preview-rail')).toHaveLength(2);
  expect(host.querySelector('.hp-profile-ad-slot')).toBeNull();
  expect(host.querySelector('.hp-p4').style.getPropertyValue('--hp-ad-preview-frame-width')).toBe('1241px');
  bodyWidth = 1903;
  await resize();
  expect(host.querySelectorAll('.hp-ad-preview-rail')).toHaveLength(0);
  expect(host.querySelector('.hp-profile-ad-slot')).not.toBeNull();
});

test.each([{ preview: true }, { path: '/admin' }, { path: '/preview/people/test' }])('leaves preview placeholders out of excluded renders: %o', async options => {
  await render(<DesignPilotFrame banner={<HeaderAdSlot framed />}><AdPreviewCatalogGrid>{cards(15)}</AdPreviewCatalogGrid></DesignPilotFrame>, options);
  expect(host.querySelector('[data-hp-ad-preview]')).toBeNull();
  expect(host.querySelector('.hp-ad-layout-preview')).toBeNull();
});

test('leaves production documents and opt-out renders with ordinary markup', async () => {
  browser.location.hostname = 'humorpedia.ru';
  await render(<DesignPilotFrame banner={<HeaderAdSlot framed />}><AdPreviewCatalogGrid>{cards(15)}</AdPreviewCatalogGrid></DesignPilotFrame>);
  expect(host.querySelector('[data-hp-ad-preview]')).toBeNull();
  expect(host.querySelector('[data-hp-header-ad-host]')).not.toBeNull();
  browser.location.hostname = 'localhost';
  process.env.REACT_APP_AD_LAYOUT_PREVIEW = 'false';
  await render(<DesignPilotFrame><AdPreviewCatalogGrid>{cards(15)}</AdPreviewCatalogGrid></DesignPilotFrame>);
  expect(host.querySelector('[data-hp-ad-preview]')).toBeNull();
});

test('does not create local placeholders for an editor session', async () => {
  localStorage.setItem('admin_token', 'session');
  await render(<DesignPilotFrame banner={<HeaderAdSlot framed />}><AdPreviewCatalogGrid>{cards(15)}</AdPreviewCatalogGrid></DesignPilotFrame>);
  expect(host.querySelector('[data-hp-ad-preview]')).toBeNull();
});
