import { usePublicWindow } from '../utils/previewMode';
import { useCallback, useEffect, useRef, useState } from 'react';

const INITIAL_FRAGMENT_TIMEOUT_MS = 5000;
const MANUAL_NAVIGATION_EVENTS = ['wheel', 'touchstart', 'pointerdown', 'keydown'];
const TOC_SCROLL_STATE = 'hpPersonTocScrollY';

export default function TeamProfileToc({ items, article, page, seasonsLoaded, layoutReady = seasonsLoaded, manageFragmentScroll = false, linkedAnchor }) {
  const browserWindow = usePublicWindow();
  const browserDocument = browserWindow?.document;
  const nav = useRef(null);
  const list = useRef(null);
  const anchorPosition = useRef(null);
  const followedHash = useRef('');
  const [activeId, setActiveId] = useState('');
  const ids = items.map(({ id }) => id).join(' ');
  const followLink = useCallback(event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const { hash } = event.currentTarget;
    goToTarget(hash, article.current, setActiveId, anchorPosition, { beforeNavigation: () => {
      event.preventDefault();
      if (hash !== browserWindow.location.hash) pushFragment(hash, manageFragmentScroll, browserWindow);
      followedHash.current = hash;
    } });
  }, [article, manageFragmentScroll, browserWindow]);

  useEffect(() => {
    const anchor = linkedAnchor?.current;
    if (!anchor) return undefined;
    anchor.addEventListener('click', followLink);
    return () => anchor.removeEventListener('click', followLink);
  }, [followLink, linkedAnchor]);

  useEffect(() => {
    const element = page.current;
    const header = element.closest('.hp-p4')?.querySelector('.hp-p4-header');
    const mobile = browserWindow.matchMedia?.('(max-width: 900px)');
    const updateSizes = () => {
      element.style.setProperty('--hp-team-header-height', `${header?.offsetHeight || 0}px`);
      element.style.setProperty('--hp-team-toc-height', `${nav.current?.offsetHeight || 0}px`);
    };
    let frame;
    const sync = () => {
      frame = undefined;
      if (anchorPosition.current !== null && Math.abs(browserWindow.scrollY - anchorPosition.current) <= 2) return;
      anchorPosition.current = null;
      const edge = (header?.offsetHeight || 0) + (mobile?.matches ? nav.current?.offsetHeight || 0 : 0) + 22;
      const sections = ids.split(' ').filter(Boolean).map(id => browserDocument.getElementById(id)).filter(Boolean);
      const visible = sections.filter(section => section.getBoundingClientRect().top <= edge);
      const atEnd = browserWindow.scrollY > 0 && browserWindow.scrollY + browserWindow.innerHeight >= browserDocument.documentElement.scrollHeight - 2;
      setActiveId((atEnd ? sections.at(-1) : visible.at(-1))?.id || '');
    };
    const schedule = () => {
      if (frame === undefined) frame = browserWindow.requestAnimationFrame(sync);
    };
    const followHash = () => {
      const { hash } = browserWindow.location;
      const scrollY = manageFragmentScroll && !hash ? browserWindow.history.state?.[TOC_SCROLL_STATE] : undefined;
      if (Number.isFinite(scrollY)) {
        anchorPosition.current = null;
        browserWindow.scrollTo({ top: scrollY, behavior: 'instant' });
      }
      followedHash.current = goToTarget(hash, article.current, setActiveId, anchorPosition) ? hash : '';
      schedule();
    };
    const measure = () => {
      updateSizes();
      schedule();
    };
    measure();
    if (!manageFragmentScroll && browserWindow.location.hash && browserWindow.location.hash !== followedHash.current) followHash();
    browserWindow.addEventListener('hashchange', followHash);
    browserWindow.addEventListener('scroll', schedule, { passive: true });
    browserWindow.addEventListener('resize', measure);
    const observer = browserWindow.ResizeObserver ? new browserWindow.ResizeObserver(measure) : null;
    if (header) observer?.observe(header);
    if (nav.current) observer?.observe(nav.current);
    return () => {
      observer?.disconnect();
      if (frame !== undefined) browserWindow.cancelAnimationFrame(frame);
      browserWindow.removeEventListener('hashchange', followHash);
      browserWindow.removeEventListener('scroll', schedule);
      browserWindow.removeEventListener('resize', measure);
    };
  }, [ids, article, page, layoutReady, manageFragmentScroll, browserWindow, browserDocument]);

  useEffect(() => {
    const hash = browserWindow.location.hash;
    if (!manageFragmentScroll || !hash || hash === followedHash.current) return undefined;
    let frame;
    let positioned = false;
    let stopped = false;
    const align = () => {
      frame = undefined;
      if (browserWindow.location.hash !== hash) return;
      positioned = goToTarget(hash, article.current, setActiveId, anchorPosition, { focus: !positioned }) || positioned;
    };
    const schedule = () => {
      if (!stopped && frame === undefined) frame = browserWindow.requestAnimationFrame(align);
    };
    // The first hash can arrive before profile media and related sections establish their sizes.
    const observer = browserWindow.ResizeObserver ? new browserWindow.ResizeObserver(schedule) : null;
    observer?.observe(page.current);
    observer?.observe(article.current);
    if (nav.current) observer?.observe(nav.current);
    page.current.querySelectorAll('.hp-team-dossier, .hp-person-actions').forEach(element => observer?.observe(element));
    const header = page.current.closest('.hp-p4')?.querySelector('.hp-p4-header');
    if (header) observer?.observe(header);
    const timer = browserWindow.setTimeout(finish, INITIAL_FRAGMENT_TIMEOUT_MS);
    function finish() {
      stopped = true;
      if (positioned && browserWindow.location.hash === hash) followedHash.current = hash;
      observer?.disconnect();
      if (frame !== undefined) browserWindow.cancelAnimationFrame(frame);
      browserWindow.clearTimeout(timer);
      browserWindow.removeEventListener('hashchange', finish);
      MANUAL_NAVIGATION_EVENTS.forEach(event => browserWindow.removeEventListener(event, finish, true));
    }
    browserWindow.addEventListener('hashchange', finish);
    MANUAL_NAVIGATION_EVENTS.forEach(event => browserWindow.addEventListener(event, finish, { capture: true, passive: true }));
    browserDocument.fonts?.ready.then(schedule);
    schedule();
    return finish;
  }, [article, page, manageFragmentScroll, browserWindow, browserDocument]);

  useEffect(() => {
    const links = list.current;
    const rail = nav.current;
    const active = links?.querySelector('[aria-current="location"]');
    if (!active) return;
    const reveal = () => {
      const bounds = links.getBoundingClientRect();
      const link = active.getBoundingClientRect();
      if (link.left < bounds.left || link.right > bounds.right - 4) {
        links.scrollLeft += link.left - bounds.left - (bounds.width - link.width) / 2;
      }
      const navBounds = rail.getBoundingClientRect();
      if (link.top < navBounds.top) rail.scrollTop += link.top - navBounds.top;
      if (link.bottom > navBounds.bottom) rail.scrollTop += link.bottom - navBounds.bottom;
    };
    const frame = browserWindow.requestAnimationFrame(reveal);
    const observer = browserWindow.ResizeObserver ? new browserWindow.ResizeObserver(reveal) : null;
    observer?.observe(active);
    observer?.observe(links);
    return () => {
      browserWindow.cancelAnimationFrame(frame);
      observer?.disconnect();
    };
  }, [activeId, ids, browserWindow]);

  if (!items.length) return null;
  return <nav ref={nav} className="hp-team-toc" aria-label="Оглавление">
    <p>Оглавление</p>
    <ul ref={list}>{items.map(({ id, title, icon: Icon }) => <li key={id}>
      <a href={`#${id}`} aria-current={activeId === id ? 'location' : undefined} onClick={followLink}>
        {Icon && <Icon size={18} aria-hidden="true" />}{title}
      </a>
    </li>)}</ul>
  </nav>;
}

function pushFragment(hash, preserveScroll, browserWindow) {
  const { history, location } = browserWindow;
  if (!preserveScroll || location.hash) {
    history.pushState(history.state, '', hash);
    return;
  }
  // The global scroll manager uses manual restoration. Keep the position on the entry we're leaving.
  const state = { ...history.state };
  delete state[TOC_SCROLL_STATE];
  history.replaceState({ ...state, [TOC_SCROLL_STATE]: browserWindow.scrollY }, '');
  history.pushState(state, '', hash);
}

function goToTarget(hash, article, setActiveId, anchorPosition, { beforeNavigation, focus = true } = {}) {
  const browserDocument = article?.ownerDocument || globalThis.document;
  const browserWindow = browserDocument?.defaultView || globalThis.window;
  if (!hash) return false;
  let id;
  try { id = decodeURIComponent(hash.slice(1)); }
  catch { return false; }
  const target = browserDocument.getElementById(id);
  if (!target || !article?.contains(target)) return false;
  beforeNavigation?.();
  const isEvent = target.hasAttribute('data-toc-event');
  const section = target.closest('[data-team-section], [data-person-section]');
  setActiveId(isEvent ? target.id : section?.id || '');
  const isSectionAnchor = target === section || target.matches('.hp-team-anchor');
  const heading = isEvent ? target.querySelector('h3') :
    isSectionAnchor ? section?.querySelector('h2:not(.sr-only)') : null;
  const focusTarget = heading || (isSectionAnchor ? section : target) || target;
  const scrollTarget = isEvent ? target :
    isSectionAnchor && section?.hasAttribute('data-person-section') ? section : focusTarget;
  if (focus) {
    focusTarget.tabIndex = -1;
    focusTarget.focus({ preventScroll: true });
  }
  scrollTarget.scrollIntoView?.({ block: 'start' });
  anchorPosition.current = browserWindow.scrollY;
  return true;
}
