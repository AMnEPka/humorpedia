import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useNavigate } from 'react-router-dom';
import HeaderAdSlot from './HeaderAdSlot';
import { PublicPreviewProvider } from '../utils/previewMode';
import { connectPublicAds } from '../utils/adfinity';

let host;
let root;
let navigate;

function Slot() {
  navigate = useNavigate();
  return <HeaderAdSlot framed />;
}

beforeEach(() => {
  localStorage.clear();
  host = document.createElement('div');
  document.body.appendChild(host);
  root = createRoot(host);
});

afterEach(async () => {
  await act(async () => root.unmount());
  host.remove();
  document.head.querySelector('script[src*="cdn.adfinity.pro"]')?.remove();
});

async function render({ path = '/people/alpha', preview = false, browserWindow } = {}) {
  await act(async () => root.render(<MemoryRouter initialEntries={[path]}>
    <PublicPreviewProvider enabled={preview} browserWindow={browserWindow}><Slot /></PublicPreviewProvider>
  </MemoryRouter>));
}

test.each(['/admin/login', '/preview/people/alpha', '/%61dmin/login', '/manager/'])('omits the slot on %s', async path => {
  await render({ path });
  expect(host.children).toHaveLength(0);
});

test('omits the slot in public preview and in an editor session', async () => {
  await render({ preview: true });
  expect(host.children).toHaveLength(0);
  localStorage.setItem('admin_token', 'test-session');
  await render();
  expect(host.children).toHaveLength(0);
});

test('React rerenders leave the SDK replacement untouched during public navigation', async () => {
  const browser = Object.assign(new EventTarget(), {
    document,
    localStorage,
    location: { origin: 'https://humorpedia.ru', pathname: '/people/alpha' },
    matchMedia: () => ({ matches: true, addEventListener() {}, removeEventListener() {} }),
  });
  await render({ browserWindow: browser });
  const stop = connectPublicAds(browser);
  const slot = host.querySelector('.hp-header-ad-slot');
  const vendor = document.createElement('div');
  vendor.className = 'adfinity_unit_20909';
  vendor.appendChild(document.createElement('iframe'));
  slot.firstChild.replaceWith(vendor);
  await act(async () => navigate('/articles/test?from=home'));
  expect(host.querySelector('.hp-header-ad-slot')).toBe(slot);
  expect(slot.firstChild).toBe(vendor);
  expect(vendor.querySelector('iframe')).not.toBeNull();
  expect(host.querySelectorAll('[data-hp-header-ad-host]')).toHaveLength(1);
  await act(async () => navigate('/'));
  expect(host.querySelector('.hp-header-ad-slot')).toBe(slot);
  expect(slot.firstChild).toBe(vendor);
  stop();
});
