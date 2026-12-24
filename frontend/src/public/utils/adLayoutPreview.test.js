import { adPreviewRailGeometry, adPreviewViewport, isAdLayoutPreview } from './adLayoutPreview';

const originalOptIn = process.env.REACT_APP_AD_LAYOUT_PREVIEW;
const browser = hostname => ({ location: { hostname, pathname: '/people' }, localStorage: { getItem: () => null } });
beforeEach(() => { process.env.REACT_APP_AD_LAYOUT_PREVIEW = 'true'; });
afterEach(() => {
  if (originalOptIn === undefined) delete process.env.REACT_APP_AD_LAYOUT_PREVIEW;
  else process.env.REACT_APP_AD_LAYOUT_PREVIEW = originalOptIn;
});

test.each(['localhost', '127.0.0.1', '[::1]', '::1'])('allows explicit opt-in on %s', hostname => {
  expect(isAdLayoutPreview(browser(hostname))).toBe(true);
});

test.each(['humorpedia.ru', '77.105.139.231', 'localhost.example.com', '192.168.1.5', undefined])('rejects non-loopback %s', hostname => {
  expect(isAdLayoutPreview(browser(hostname))).toBe(false);
});

test.each(['', 'false', 'TRUE', undefined])('requires exact opt-in %s', value => {
  process.env.REACT_APP_AD_LAYOUT_PREVIEW = value;
  expect(isAdLayoutPreview(browser('localhost'))).toBe(false);
});

test.each(['/admin', '/admin/login', '/preview/people/a', '/%61dmin/', '/%65ditor/', '/editor/a', '/manager', '/connectors', '/%'])('omits preview on %s', path => {
  expect(isAdLayoutPreview(browser('localhost'), path)).toBe(false);
});

test('omits editorial preview, editor sessions and inaccessible browser storage', () => {
  const local = browser('localhost');
  expect(isAdLayoutPreview(local, '/people', true)).toBe(false);
  local.localStorage.getItem = () => 'admin-session';
  expect(isAdLayoutPreview(local)).toBe(false);
  local.localStorage.getItem = () => { throw new Error('denied'); };
  expect(isAdLayoutPreview(local)).toBe(false);
});

test.each([[1903, 900], [1904, 479], [800, 1000]])('hides both fields at %d × %d', (width, height) => {
  expect(adPreviewRailGeometry(width, height)).toBeNull();
});

test('at the inclusive minimum keeps 16px at viewport edges and content', () => {
  const geometry = adPreviewRailGeometry(1904, 480, 130);
  expect(geometry).toEqual({ frameWidth: 1240, left: 16, right: 1588, top: 146 });
  const frameLeft = (1904 - geometry.frameWidth) / 2;
  expect(frameLeft - geometry.left - 300).toBe(16);
  expect(geometry.right - frameLeft - geometry.frameWidth).toBe(16);
  expect(1904 - geometry.right - 300).toBe(16);
});

test('caps the content at 1280 and centers the squares vertically below the header', () => {
  expect(adPreviewRailGeometry(2560, 1080, 130)).toEqual({ frameWidth: 1280, left: 324, right: 1936, top: 390 });
  expect(adPreviewRailGeometry(1944, 480, 150).top).toBe(166);
});

test('uses the body width when html includes the reserved scrollbar gutter', () => {
  const viewport = adPreviewViewport({ document: {
    documentElement: { clientWidth: 1920, clientHeight: 900 }, body: { clientWidth: 1905 },
  } });
  expect(viewport).toEqual({ width: 1905, height: 900 });
  expect(adPreviewRailGeometry(viewport.width, viewport.height)).toEqual({ frameWidth: 1241, left: 16, right: 1589, top: 300 });
});
