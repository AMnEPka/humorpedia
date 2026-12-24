import { useLayoutEffect, useRef } from 'react';
import { useExpandedPublicAds, usePublicAdRailGeometry } from '../utils/publicAdPlacements';
import { usePublicWindow } from '../utils/previewMode';
import './PublicAdPlacements.css';

// React owns only the empty host. The SDK can replace the vendor node entirely.
export function PublicInlineAdSlot() {
  const enabled = useExpandedPublicAds();
  const browser = usePublicWindow();
  const hostRef = useRef(null);
  useLayoutEffect(() => {
    if (!enabled) return undefined;
    const host = hostRef.current;
    const media = browser.matchMedia?.('(min-width: 1024px)');
    let block;
    const update = () => {
      const next = media?.matches ? 20909 : 20911;
      if (next === block) return;
      const vendor = browser.document.createElement('div');
      vendor.className = `adfinity_block_${next}`;
      host.replaceChildren(vendor);
      block = next;
    };
    update();
    media?.addEventListener?.('change', update);
    return () => { media?.removeEventListener?.('change', update); host.replaceChildren(); };
  }, [enabled, browser]);
  return enabled ? <aside ref={hostRef} className="hp-inline-ad-slot" aria-label="Реклама" /> : null;
}

export function PublicAdRails() {
  const geometry = usePublicAdRailGeometry();
  const browser = usePublicWindow();
  const hostRef = useRef(null);
  const visible = Boolean(geometry);
  useLayoutEffect(() => {
    if (!visible) return undefined;
    const host = hostRef.current;
    const rails = ['left', 'right'].map(side => {
      const holder = browser.document.createElement('aside');
      holder.className = 'hp-public-ad-rail';
      holder.dataset.hpAdRail = side;
      holder.setAttribute('aria-label', 'Реклама');
      const vendor = browser.document.createElement('div');
      vendor.className = 'adfinity_block_20913';
      holder.appendChild(vendor);
      host.appendChild(holder);
      return holder;
    });
    return () => rails.forEach(rail => rail.remove());
  }, [visible, browser]);
  useLayoutEffect(() => {
    const host = hostRef.current;
    const frame = host.closest('.hp-p4');
    frame.toggleAttribute('data-hp-public-ad-rails', visible);
    if (visible) {
      frame.style.setProperty('--hp-public-ad-frame-width', `${geometry.frameWidth}px`);
      for (const holder of host.children) {
        holder.style.left = `${geometry[holder.dataset.hpAdRail]}px`;
        holder.style.top = `${geometry.top}px`;
      }
    } else frame.style.removeProperty('--hp-public-ad-frame-width');
    return () => {
      frame.removeAttribute('data-hp-public-ad-rails');
      frame.style.removeProperty('--hp-public-ad-frame-width');
    };
  }, [geometry, visible]);
  return <div ref={hostRef} className="hp-public-ad-rails" />;
}
