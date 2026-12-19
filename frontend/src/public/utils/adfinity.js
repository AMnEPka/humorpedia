const publicOrigin = 'https://humorpedia.ru';
const sdkUrl = 'https://cdn.adfinity.pro/code/humorpedia.ru/adfinity.js';
const popupBlock = 20907;
const mobileViewport = '(max-width: 900px)';
const adminTokenKey = 'admin_token';
const popupRequested = new WeakSet();
const headerBanners = new WeakMap();
const headerDesktopViewport = '(min-width: 1024px)';

export function isRestrictedAdPath(pathname) {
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
  return browser.location.origin === publicOrigin && !isRestrictedAdPath(browser.location.pathname)
    && hasPublicAdSession(browser);
}

const findScript = document => document.head.querySelector(`script[src="${sdkUrl}"]`);

export function requiresAdFreeNavigation(pathname, browser = window) {
  return browser.location.origin === publicOrigin && isRestrictedAdPath(pathname) && !!findScript(browser.document);
}

function connectHeaderBanner(browser) {
  const { document } = browser;
  const desktop = browser.matchMedia?.(headerDesktopViewport);
  let banner = headerBanners.get(browser);
  if (!banner) {
    const element = document.createElement('aside');
    element.className = 'hp-header-ad-slot';
    element.setAttribute('aria-label', 'Реклама');
    banner = { element, block: null };
    headerBanners.set(browser, banner);
  }
  const update = () => {
    const nativeHost = document.querySelector('#html-pilot-fallback [data-hp-header-ad-host]');
    if (banner.failed || !isPublicDocument(browser)) {
      nativeHost?.classList.remove('hp-header-ad-host--pending');
      banner.element.remove();
      return;
    }
    // Native резервирует место; SDK получает узел только в постоянном React-каркасе.
    // Перенос уже загруженного iframe между каркасами перезапускает его документ.
    if (nativeHost) {
      nativeHost.classList.add('hp-header-ad-host--pending');
      return;
    }
    const host = document.querySelector('[data-hp-header-ad-host]');
    if (!host) return;
    const block = desktop?.matches ? 20909 : 20911;
    if (banner.block !== block) {
      const vendor = document.createElement('div');
      vendor.className = `adfinity_block_${block}`;
      // SDK может заменить исходный div. Его DOM принадлежит только SDK.
      banner.element.replaceChildren(vendor);
      banner.block = block;
    }
    if (banner.element.parentNode !== host) host.appendChild(banner.element);
  };
  const Observer = browser.MutationObserver || globalThis.MutationObserver;
  const observer = new Observer(update);
  observer.observe(document.body, { childList: true, subtree: true });
  desktop?.addEventListener?.('change', update);
  update();
  return {
    fail: () => { banner.failed = true; update(); },
    stop: () => {
      observer.disconnect();
      desktop?.removeEventListener?.('change', update);
    },
  };
}

export function connectPublicAds(browser = window) {
  if (!isPublicDocument(browser)) return undefined;

  const { document } = browser;
  const headerBanner = connectHeaderBanner(browser);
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
  script.addEventListener('error', headerBanner.fail, { once: true });
  mobile?.addEventListener?.('change', startPopup);
  const onStorage = event => {
    if (event.key === adminTokenKey && event.newValue) browser.location.reload();
  };
  browser.addEventListener('storage', onStorage);
  if (shouldAppend) document.head.appendChild(script);
  startPopup();

  return () => {
    headerBanner.stop();
    script.removeEventListener('load', startPopup);
    script.removeEventListener('error', headerBanner.fail);
    mobile?.removeEventListener?.('change', startPopup);
    browser.removeEventListener('storage', onStorage);
  };
}
