import { connectPublicAds, requiresAdFreeNavigation } from './adfinity';

const scriptUrl = 'https://cdn.adfinity.pro/code/humorpedia.ru/adfinity.js';
const sdkScript = () => document.head.querySelector(`script[src="${scriptUrl}"]`);

function browser({ mobile = true, desktop = false, origin = 'https://humorpedia.ru', pathname = '/', staff = false } = {}) {
  const media = new EventTarget();
  media.matches = mobile;
  const headerMedia = new EventTarget();
  headerMedia.matches = desktop;
  const window = Object.assign(new EventTarget(), {
    document,
    location: { origin, pathname, reload: jest.fn() },
    localStorage: { getItem: key => key === 'admin_token' && staff ? 'test-token' : null },
    matchMedia: jest.fn(query => query === '(min-width: 1024px)' ? headerMedia : media),
  });
  return { window, media, headerMedia };
}

afterEach(() => {
  sdkScript()?.remove();
  document.body.replaceChildren();
});

test('starts the mobile popup once after the async head script loads', () => {
  const { window } = browser();
  const stopFirst = connectPublicAds(window);
  const script = sdkScript();
  expect(script.async).toBe(true);
  expect(window.matchMedia).toHaveBeenCalledWith('(max-width: 900px)');

  stopFirst();
  const stopSecond = connectPublicAds(window);
  expect(sdkScript()).toBe(script);
  window.adfinity = { launchBlock: jest.fn() };
  script.dispatchEvent(new Event('load'));
  stopSecond();

  const stopThird = connectPublicAds(window);
  expect(window.adfinity.launchBlock).toHaveBeenCalledTimes(1);
  expect(window.adfinity.launchBlock).toHaveBeenCalledWith(20907);
  stopThird();
});

test('reuses the server head and waits for a mobile viewport before launching', () => {
  const script = document.createElement('script');
  script.src = scriptUrl;
  document.head.appendChild(script);
  const { window, media } = browser({ mobile: false });
  window.adfinity = { launchBlock: jest.fn() };
  const stop = connectPublicAds(window);
  expect(document.head.querySelectorAll(`script[src="${scriptUrl}"]`)).toHaveLength(1);
  expect(window.adfinity.launchBlock).not.toHaveBeenCalled();

  media.matches = true;
  media.dispatchEvent(new Event('change'));
  expect(window.adfinity.launchBlock).toHaveBeenCalledWith(20907);
  stop();
});

test.each([
  ['https://humorpedia.ru', '/%61dmin/login'],
  ['https://humorpedia.ru', '/preview/people/alpha'],
  ['http://localhost:3000', '/people/alpha'],
])('leaves ads off on %s%s', (origin, pathname) => {
  const { window } = browser({ origin, pathname });
  connectPublicAds(window);
  expect(sdkScript()).toBeNull();
});

test('does not launch after leaving the public layout or when the SDK is unavailable', () => {
  const { window, media } = browser();
  const stop = connectPublicAds(window);
  const script = sdkScript();
  script.dispatchEvent(new Event('error'));
  media.dispatchEvent(new Event('change'));
  stop();

  window.adfinity = { launchBlock: jest.fn() };
  script.dispatchEvent(new Event('load'));
  expect(window.adfinity.launchBlock).not.toHaveBeenCalled();
});

test('does not load a third-party script alongside an editor session', () => {
  const { window } = browser({ staff: true });
  connectPublicAds(window);
  expect(sdkScript()).toBeNull();
});

test('leaves a document carrying the SDK before displaying the admin route', () => {
  const { window } = browser();
  expect(requiresAdFreeNavigation('/admin/login', window)).toBe(false);
  const stop = connectPublicAds(window);
  expect(requiresAdFreeNavigation('/%61dmin/login', window)).toBe(true);
  expect(requiresAdFreeNavigation('/people/alpha', window)).toBe(false);
  window.dispatchEvent(new StorageEvent('storage', { key: 'admin_token', newValue: 'test-token' }));
  expect(window.location.reload).toHaveBeenCalledTimes(1);
  stop();
});

const flushDom = () => new Promise(resolve => setTimeout(resolve, 0));
const adHost = () => {
  const host = document.createElement('div');
  host.setAttribute('data-hp-header-ad-host', '');
  document.body.appendChild(host);
  return host;
};

test.each([[false, 20911], [true, 20909]])('mounts only the matching header block before requesting the SDK (desktop=%s)', (desktop, block) => {
  const host = adHost();
  const { window } = browser({ desktop });
  const append = jest.spyOn(document.head, 'appendChild');
  append.mockImplementationOnce(script => {
    expect(host.querySelectorAll(`[class^="adfinity_block_"]`)).toHaveLength(1);
    expect(host.querySelector(`.adfinity_block_${block}`)).not.toBeNull();
    return Node.prototype.appendChild.call(document.head, script);
  });
  const stop = connectPublicAds(window);
  expect(host.querySelector('.hp-header-ad-slot').textContent).toBe('');
  expect(window.matchMedia).toHaveBeenCalledWith('(min-width: 1024px)');
  stop();
  append.mockRestore();
});

test('waits for the permanent React host before creating a vendor node and preserves SDK replacement', async () => {
  const native = document.createElement('div');
  native.id = 'html-pilot-fallback';
  const nativeHost = adHost();
  native.appendChild(nativeHost);
  document.body.prepend(native);
  const reactHost = adHost();
  const { window } = browser({ desktop: true, mobile: false });
  const stop = connectPublicAds(window);
  expect(nativeHost.classList.contains('hp-header-ad-host--pending')).toBe(true);
  expect(document.querySelector('.hp-header-ad-slot')).toBeNull();
  expect(document.querySelector('[class^="adfinity_block_"]')).toBeNull();
  expect(reactHost.children).toHaveLength(0);
  stop();
  const stopReplay = connectPublicAds(window);
  expect(nativeHost.children).toHaveLength(0);
  native.remove();
  await flushDom();
  const slot = reactHost.querySelector('.hp-header-ad-slot');
  expect(slot.querySelector('.adfinity_block_20909')).not.toBeNull();
  const sdk = document.createElement('div');
  sdk.className = 'adfinity_unit_20909';
  sdk.appendChild(document.createElement('iframe'));
  slot.firstChild.replaceWith(sdk);
  await flushDom();
  expect(slot.firstChild).toBe(sdk);
  expect(reactHost.firstChild).toBe(slot);
  expect(slot.firstChild).toBe(sdk);
  expect(sdk.querySelector('iframe')).not.toBeNull();

  window.location.pathname = '/people/alpha';
  document.body.appendChild(document.createElement('p'));
  await flushDom();
  expect(reactHost.firstChild).toBe(slot);
  expect(slot.firstChild).toBe(sdk);
  expect(document.querySelectorAll('.hp-header-ad-slot')).toHaveLength(1);
  expect(document.head.querySelectorAll(`script[src="${scriptUrl}"]`)).toHaveLength(1);
  stopReplay();
});

test('collapses the native placeholder after a failed SDK load without starting an ad', async () => {
  const native = document.createElement('div');
  native.id = 'html-pilot-fallback';
  const nativeHost = adHost();
  native.appendChild(nativeHost);
  document.body.appendChild(native);
  const reactHost = adHost();
  const { window } = browser();
  const stop = connectPublicAds(window);
  sdkScript().dispatchEvent(new Event('error'));
  expect(nativeHost.classList.contains('hp-header-ad-host--pending')).toBe(false);
  native.remove();
  await flushDom();
  expect(reactHost.children).toHaveLength(0);
  stop();
});

test('switches the header block at 1024px without launching it as a popup or touching 20913', () => {
  const host = adHost();
  const profile = document.createElement('div');
  profile.className = 'adfinity_block_20913';
  document.body.appendChild(profile);
  const { window, headerMedia } = browser({ desktop: true });
  window.adfinity = { launchBlock: jest.fn() };
  const stop = connectPublicAds(window);
  expect(host.querySelector('.adfinity_block_20909')).not.toBeNull();
  headerMedia.matches = false;
  headerMedia.dispatchEvent(new Event('change'));
  expect(host.querySelector('.adfinity_block_20909')).toBeNull();
  expect(host.querySelectorAll('.adfinity_block_20911')).toHaveLength(1);
  headerMedia.matches = true;
  headerMedia.dispatchEvent(new Event('change'));
  expect(host.querySelector('.adfinity_block_20911')).toBeNull();
  expect(host.querySelectorAll('.adfinity_block_20909')).toHaveLength(1);
  expect(document.querySelector('.adfinity_block_20913')).toBe(profile);
  expect(window.adfinity.launchBlock.mock.calls).toEqual([[20907]]);
  stop();
});

test('collapses the header after an SDK error and keeps it collapsed on later DOM changes', async () => {
  const host = adHost();
  const { window } = browser();
  const stop = connectPublicAds(window);
  expect(host.querySelector('.hp-header-ad-slot')).not.toBeNull();
  sdkScript().dispatchEvent(new Event('error'));
  expect(host.children).toHaveLength(0);
  document.body.appendChild(document.createElement('p'));
  await flushDom();
  expect(host.children).toHaveLength(0);
  stop();
  const stopReplay = connectPublicAds(window);
  expect(host.children).toHaveLength(0);
  stopReplay();
});

test.each([
  { origin: 'http://localhost:3000' },
  { pathname: '/preview/people/alpha' },
  { pathname: '/%61dmin/login' },
  { staff: true },
])('does not fill a header host on a non-public document: %j', options => {
  const host = adHost();
  const { window } = browser(options);
  connectPublicAds(window);
  expect(host.children).toHaveLength(0);
  expect(sdkScript()).toBeNull();
});
