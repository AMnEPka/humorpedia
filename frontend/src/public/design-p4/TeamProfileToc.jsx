import { useEffect, useRef, useState } from 'react';

export default function TeamProfileToc({ items, article, page, seasonsLoaded }) {
  const nav = useRef(null);
  const list = useRef(null);
  const anchorPosition = useRef(null);
  const followedHash = useRef('');
  const [activeId, setActiveId] = useState('');
  const ids = items.map(({ id }) => id).join(' ');

  useEffect(() => {
    const element = page.current;
    const header = element.closest('.hp-p4')?.querySelector('.hp-p4-header');
    const mobile = window.matchMedia?.('(max-width: 900px)');
    const updateSizes = () => {
      element.style.setProperty('--hp-team-header-height', `${header?.offsetHeight || 0}px`);
      element.style.setProperty('--hp-team-toc-height', `${nav.current?.offsetHeight || 0}px`);
    };
    let frame;
    const sync = () => {
      frame = undefined;
      if (anchorPosition.current !== null && Math.abs(window.scrollY - anchorPosition.current) <= 2) return;
      anchorPosition.current = null;
      const edge = (header?.offsetHeight || 0) + (mobile?.matches ? nav.current?.offsetHeight || 0 : 0) + 22;
      const sections = ids.split(' ').filter(Boolean).map(id => document.getElementById(id)).filter(Boolean);
      const visible = sections.filter(section => section.getBoundingClientRect().top <= edge);
      const atEnd = window.scrollY > 0 && window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2;
      setActiveId((atEnd ? sections.at(-1) : visible.at(-1))?.id || '');
    };
    const schedule = () => {
      if (frame === undefined) frame = window.requestAnimationFrame(sync);
    };
    const followHash = () => {
      followedHash.current = goToTarget(window.location.hash, article.current, setActiveId, anchorPosition)
        ? window.location.hash : '';
      schedule();
    };
    const measure = () => {
      updateSizes();
      schedule();
    };
    measure();
    if (window.location.hash && window.location.hash !== followedHash.current) followHash();
    window.addEventListener('hashchange', followHash);
    window.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('resize', measure);
    const observer = window.ResizeObserver ? new window.ResizeObserver(measure) : null;
    if (header) observer?.observe(header);
    if (nav.current) observer?.observe(nav.current);
    return () => {
      observer?.disconnect();
      if (frame !== undefined) window.cancelAnimationFrame(frame);
      window.removeEventListener('hashchange', followHash);
      window.removeEventListener('scroll', schedule);
      window.removeEventListener('resize', measure);
    };
  }, [ids, article, page, seasonsLoaded]);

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
    const frame = window.requestAnimationFrame(reveal);
    const observer = window.ResizeObserver ? new window.ResizeObserver(reveal) : null;
    observer?.observe(active);
    observer?.observe(links);
    return () => {
      window.cancelAnimationFrame(frame);
      observer?.disconnect();
    };
  }, [activeId, ids]);

  if (!items.length) return null;
  return <nav ref={nav} className="hp-team-toc" aria-label="Оглавление">
    <p>Оглавление</p>
    <ul ref={list}>{items.map(({ id, title, icon: Icon }) => <li key={id}>
      <a href={`#${id}`} aria-current={activeId === id ? 'location' : undefined}
        onClick={event => {
          if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
          const { hash } = event.currentTarget;
          if (!goToTarget(hash, article.current, setActiveId, anchorPosition)) return;
          event.preventDefault();
          if (hash !== window.location.hash) window.history.pushState(window.history.state, '', hash);
          followedHash.current = hash;
        }}>{Icon && <Icon size={18} aria-hidden="true" />}{title}</a>
    </li>)}</ul>
  </nav>;
}

function goToTarget(hash, article, setActiveId, anchorPosition) {
  if (!hash) return false;
  let id;
  try { id = decodeURIComponent(hash.slice(1)); }
  catch { return false; }
  const target = document.getElementById(id);
  if (!target || !article?.contains(target)) return false;
  const section = target.closest('[data-team-section]');
  setActiveId(section?.id || '');
  const heading = target === section || target.matches('.hp-team-anchor') ? section?.querySelector('h2') : target;
  if (heading) {
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
    heading.scrollIntoView?.({ block: 'start' });
  }
  anchorPosition.current = window.scrollY;
  return true;
}
