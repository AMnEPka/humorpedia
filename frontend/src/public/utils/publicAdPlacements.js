import { useCallback, useLayoutEffect, useState, useSyncExternalStore } from 'react';
import { useLocation } from 'react-router-dom';
import { isRestrictedAdPath, publicAdsReady, subscribePublicAds } from './adfinity';
import { adPreviewRailGeometry, adPreviewViewport } from './adLayoutPreview';
import { usePublicPreview, usePublicWindow } from './previewMode';

export function useExpandedPublicAds() {
  const browser = usePublicWindow();
  const preview = usePublicPreview();
  const { pathname } = useLocation();
  const subscribe = useCallback(listener => subscribePublicAds(browser, listener), [browser]);
  const snapshot = useCallback(() => publicAdsReady(browser), [browser]);
  const ready = useSyncExternalStore(subscribe, snapshot, () => false);
  return ready && !preview && !isRestrictedAdPath(pathname) && !/^\/+editor(?:\/|$)/i.test(pathname);
}

export function usePublicAdRailGeometry() {
  const enabled = useExpandedPublicAds();
  const browser = usePublicWindow();
  const [geometry, setGeometry] = useState(null);
  useLayoutEffect(() => {
    if (!enabled) return undefined;
    const root = browser.document.documentElement;
    // The native fallback may still carry another header during hydration.
    // Observe the permanent React shell rather than that temporary document.
    const header = browser.document.querySelector('#root .hp-p4-header');
    const update = () => {
      const { width, height } = adPreviewViewport(browser);
      const next = adPreviewRailGeometry(width, height, header?.getBoundingClientRect().bottom || 0);
      setGeometry(previous => JSON.stringify(previous) === JSON.stringify(next) ? previous : next);
    };
    update();
    const observer = browser.ResizeObserver ? new browser.ResizeObserver(update) : null;
    observer?.observe(root);
    if (browser.document.body) observer?.observe(browser.document.body);
    if (header) observer?.observe(header);
    browser.addEventListener('resize', update);
    browser.addEventListener('scroll', update, { passive: true });
    return () => {
      observer?.disconnect();
      browser.removeEventListener('resize', update);
      browser.removeEventListener('scroll', update);
    };
  }, [enabled, browser]);
  return enabled ? geometry : null;
}
