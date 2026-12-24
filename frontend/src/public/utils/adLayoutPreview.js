import { useLocation } from 'react-router-dom';
import { useLayoutEffect, useState } from 'react';
import { hasPublicAdSession, isRestrictedAdPath } from './adfinity';
import { usePublicPreview, usePublicWindow } from './previewMode';

// A build-time opt-in and a loopback document are both required. Public URLs
// cannot turn this on with a query parameter or browser storage.
export function isAdLayoutPreview(browser, pathname = browser?.location?.pathname, editorialPreview = false) {
  return process.env.REACT_APP_AD_LAYOUT_PREVIEW === 'true'
    && ['localhost', '127.0.0.1', '[::1]', '::1'].includes(browser?.location?.hostname)
    && !editorialPreview
    && hasPublicAdSession(browser)
    && typeof pathname === 'string'
    && !isRestrictedAdPath(pathname)
    && !/^\/+editor(?:\/|$)/i.test(decodeURIComponent(pathname));
}

export function useAdLayoutPreview() {
  const browser = usePublicWindow();
  const { pathname } = useLocation();
  const editorialPreview = usePublicPreview();
  return isAdLayoutPreview(browser, pathname, editorialPreview);
}

export function adPreviewViewport(browser) {
  const { documentElement, body } = browser.document;
  // With scrollbar-gutter: stable, Chrome can report the full window width on
  // html.clientWidth while the body and the actual frame lose the gutter.
  return {
    width: Math.min(documentElement.clientWidth, body?.clientWidth || documentElement.clientWidth),
    height: documentElement.clientHeight,
  };
}

export function useAdPreviewRailsAvailable() {
  const enabled = useAdLayoutPreview();
  const browser = usePublicWindow();
  const [available, setAvailable] = useState(false);
  useLayoutEffect(() => {
    if (!enabled) return undefined;
    const root = browser.document.documentElement;
    const update = () => {
      const { width, height } = adPreviewViewport(browser);
      setAvailable(Boolean(adPreviewRailGeometry(width, height)));
    };
    update();
    const observer = browser.ResizeObserver ? new browser.ResizeObserver(update) : null;
    observer?.observe(root);
    if (browser.document.body) observer?.observe(browser.document.body);
    browser.addEventListener('resize', update);
    return () => { observer?.disconnect(); browser.removeEventListener('resize', update); };
  }, [enabled, browser]);
  return enabled && available;
}

export function adPreviewRailGeometry(width, height, headerBottom = 0) {
  if (width < 1904 || height < 480) return null;
  const frameWidth = Math.min(1280, width - 664);
  const frameLeft = (width - frameWidth) / 2;
  return {
    frameWidth,
    left: frameLeft - 316,
    right: frameLeft + frameWidth + 16,
    top: Math.max((height - 300) / 2, headerBottom + 16),
  };
}
