import { Children, useLayoutEffect, useRef, useState } from 'react';
import { adPreviewRailGeometry, adPreviewViewport, useAdLayoutPreview } from '../utils/adLayoutPreview';
import { usePublicWindow } from '../utils/previewMode';
import './AdLayoutPreview.css';

export function AdPreviewPlaceholder({ placement = 'inline', className = '', style }) {
  const enabled = useAdLayoutPreview();
  if (!enabled) return null;
  const square = placement === 'left' || placement === 'right';
  const labels = { header: 'Под шапкой', inline: 'Вторая полоса', left: 'Левое поле', right: 'Правое поле' };
  return <aside className={`hp-ad-preview-placeholder ${className}`} data-hp-ad-preview={placement}
    style={style} aria-label="Рекламное место: локальный макет">
    <span>{labels[placement]}</span>
    <small>{square ? '300 × 300' : 'Высота 200 px · ширина контейнера'}</small>
  </aside>;
}

export function AdPreviewRails() {
  const browser = usePublicWindow();
  const railsRef = useRef(null);
  const [geometry, setGeometry] = useState(null);
  useLayoutEffect(() => {
    const frame = railsRef.current.closest('.hp-p4');
    const documentElement = browser.document.documentElement;
    const header = frame.querySelector('.hp-p4-header');
    const update = () => {
      const { width, height } = adPreviewViewport(browser);
      const next = adPreviewRailGeometry(width, height, header?.getBoundingClientRect().bottom || 0);
      frame.toggleAttribute('data-hp-ad-preview-rails', Boolean(next));
      if (next) frame.style.setProperty('--hp-ad-preview-frame-width', `${next.frameWidth}px`);
      else frame.style.removeProperty('--hp-ad-preview-frame-width');
      setGeometry(previous => JSON.stringify(previous) === JSON.stringify(next) ? previous : next);
    };
    update();
    const observer = browser.ResizeObserver ? new browser.ResizeObserver(update) : null;
    observer?.observe(documentElement);
    if (browser.document.body) observer?.observe(browser.document.body);
    if (header) observer?.observe(header);
    browser.addEventListener('resize', update);
    browser.addEventListener('scroll', update, { passive: true });
    return () => {
      observer?.disconnect();
      browser.removeEventListener('resize', update);
      browser.removeEventListener('scroll', update);
      frame.removeAttribute('data-hp-ad-preview-rails');
      frame.style.removeProperty('--hp-ad-preview-frame-width');
    };
  }, [browser]);
  return <div ref={railsRef} className="hp-ad-preview-rails">{geometry && ['left', 'right'].map(side => <AdPreviewPlaceholder key={side} placement={side}
    className="hp-ad-preview-rail" style={{ left: geometry[side], top: geometry.top }} />)}</div>;
}

function gridColumns(template) {
  if (!template || template === 'none') return 0;
  const repeat = template.match(/^repeat\(\s*(\d+)\s*,/);
  return repeat ? Number(repeat[1]) : template.trim().split(/\s+(?![^(]*\))/).length;
}

// Keep cards in their existing grid and order. The full-width list item starts
// only after two complete rows, with at least one card following it.
export function AdPreviewCatalogGrid({ children, ...props }) {
  const enabled = useAdLayoutPreview();
  const browser = usePublicWindow();
  const gridRef = useRef(null);
  const [columns, setColumns] = useState(0);
  const cards = Children.toArray(children);
  useLayoutEffect(() => {
    if (!enabled) return undefined;
    const grid = gridRef.current;
    const update = () => setColumns(gridColumns(browser.getComputedStyle(grid).gridTemplateColumns));
    update();
    const observer = browser.ResizeObserver ? new browser.ResizeObserver(update) : null;
    observer?.observe(grid);
    browser.addEventListener('resize', update);
    return () => {
      observer?.disconnect();
      browser.removeEventListener('resize', update);
    };
  }, [enabled, browser, cards.length]);
  const index = columns * 2;
  const insert = enabled && index > 0 && cards.length > index;
  return <ul {...props} ref={gridRef}>{insert ? [
    ...cards.slice(0, index),
    <li key="ad-layout-preview" className="hp-ad-preview-grid-row"><AdPreviewPlaceholder /></li>,
    ...cards.slice(index),
  ] : enabled ? cards : children}</ul>;
}
