const publicOrigin = 'https://humorpedia.ru';
const sdkUrl = 'https://cdn.adfinity.pro/code/humorpedia.ru/adfinity.js';
const popupBlock = 20907;
const mobileViewport = '(max-width: 900px)';
const adminTokenKey = 'admin_token';
const popupRequested = new WeakSet();

function isRestrictedPath(pathname) {
  try {
    return /^\/+(?:admin|preview|manager|connectors)(?:\/|$)/i.test(decodeURIComponent(pathname));
  } catch {
    return true;
  }
}

export function hasPublicAdSession(browser = window) {
  try {
    return !browser.localStorage.getItem(adminTokenKey);
  } catch {
    return false;
  }
}

function isPublicDocument(browser) {
  return browser.location.origin === publicOrigin && !isRestrictedPath(browser.location.pathname)
    && hasPublicAdSession(browser);
}

const findScript = document => document.head.querySelector(`script[src="${sdkUrl}"]`);

export function requiresAdFreeNavigation(pathname, browser = window) {
  return browser.location.origin === publicOrigin && isRestrictedPath(pathname) && !!findScript(browser.document);
}

export function connectPublicAds(browser = window) {
  if (!isPublicDocument(browser)) return undefined;

  const { document } = browser;
  const mobile = browser.matchMedia?.(mobileViewport);
  const startPopup = () => {
    const sdk = browser.adfinity;
    if (!mobile?.matches || popupRequested.has(browser) || !isPublicDocument(browser)
      || typeof sdk?.launchBlock !== 'function') return;

    popupRequested.add(browser);
    try {
      Promise.resolve(sdk.launchBlock(popupBlock)).catch(() => {});
    } catch {
      // An unavailable ad must not affect public navigation.
    }
  };

  let script = findScript(document);
  const shouldAppend = !script;
  if (shouldAppend) {
    script = document.createElement('script');
    script.src = sdkUrl;
    script.async = true;
  }
  script.addEventListener('load', startPopup, { once: true });
  mobile?.addEventListener?.('change', startPopup);
  const onStorage = event => {
    if (event.key === adminTokenKey && event.newValue) browser.location.reload();
  };
  browser.addEventListener('storage', onStorage);
  if (shouldAppend) document.head.appendChild(script);
  startPopup();

  return () => {
    script.removeEventListener('load', startPopup);
    mobile?.removeEventListener?.('change', startPopup);
    browser.removeEventListener('storage', onStorage);
  };
}
