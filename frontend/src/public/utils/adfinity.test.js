import { connectPublicAds, requiresAdFreeNavigation } from './adfinity';

const scriptUrl = 'https://cdn.adfinity.pro/code/humorpedia.ru/adfinity.js';
const sdkScript = () => document.head.querySelector(`script[src="${scriptUrl}"]`);

function browser({ mobile = true, origin = 'https://humorpedia.ru', pathname = '/', staff = false } = {}) {
  const media = new EventTarget();
  media.matches = mobile;
  const window = Object.assign(new EventTarget(), {
    document,
    location: { origin, pathname, reload: jest.fn() },
    localStorage: { getItem: key => key === 'admin_token' && staff ? 'test-token' : null },
    matchMedia: jest.fn(() => media),
  });
  return { window, media };
}

afterEach(() => sdkScript()?.remove());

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
