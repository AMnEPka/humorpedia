import { useCallback, useEffect, useRef, useState } from 'react';
import { BookOpen, CalendarDays, Clapperboard, GitBranch, HeartHandshake, List, Mic, Trophy, UserRound, Users } from 'lucide-react';

const ICONS = { person: UserRound, history: BookOpen, family: HeartHandshake, timeline: GitBranch, calendar: CalendarDays, projects: Clapperboard, shows: Mic, results: Trophy, team: Users, stage: GitBranch };

export function tocIcon(item) {
  if (/личн\S*\s+жизн|семь|семейн|супруг|дети/i.test(String(item.label || ''))) return HeartHandshake;
  if (ICONS[item.icon]) return ICONS[item.icon];
  const label = String(item.label || '').toLowerCase();
  if (/истори|биограф|о сезоне/.test(label)) return BookOpen;
  if (/хронолог/.test(label)) return GitBranch;
  if (/состав|команд|участник/.test(label)) return Users;
  if (/результат|финал|побед|турнир/.test(label)) return Trophy;
  if (/год|этап/.test(label)) return CalendarDays;
  if (/проект|шоу/.test(label)) return Clapperboard;
  return BookOpen;
}

export default function PageToc({ items, supplementTargetRef, inline = false }) {
  const sentinel = useRef(null);
  const nav = useRef(null);
  const wasDocked = useRef(false);
  const [entranceHeight, setEntranceHeight] = useState(0);
  const [docked, setDocked] = useState(false);
  const [activeId, setActiveId] = useState(items[0]?.id);
  const [supplement, setSupplement] = useState(null);
  const [rail, setRail] = useState({ present: false, flow: false, height: 340, top: 110 });
  const setSupplementTarget = useCallback(element => {
    setSupplement(element);
    supplementTargetRef?.(element);
  }, [supplementTargetRef]);

  useEffect(() => {
    if (!supplement) return undefined;
    const ownerWindow = supplement.ownerDocument.defaultView;
    const update = () => {
      const present = supplement.childElementCount > 0;
      const top = supplement.closest('.hp-p4')?.querySelector('header')?.getBoundingClientRect().height || 110;
      const available = ownerWindow.innerHeight - top - supplement.getBoundingClientRect().height - 44;
      setRail(previous => {
        const next = { present, flow: present && available < 84, height: Math.max(84, available), top: top + 16 };
        return Object.keys(next).every(key => next[key] === previous[key]) ? previous : next;
      });
    };
    update();
    const observer = ownerWindow.ResizeObserver ? new ownerWindow.ResizeObserver(update) : null;
    observer?.observe(supplement);
    const mutations = new ownerWindow.MutationObserver(update);
    mutations.observe(supplement, { childList: true, subtree: true });
    ownerWindow.addEventListener('resize', update);
    return () => { observer?.disconnect(); mutations.disconnect(); ownerWindow.removeEventListener('resize', update); };
  }, [supplement]);

  useEffect(() => {
    const ownerDocument = sentinel.current?.ownerDocument;
    const ownerWindow = ownerDocument?.defaultView;
    if (!ownerWindow) return undefined;
    const update = () => {
      // The sentinel stays at the content entrance when the mobile rail becomes fixed.
      if (!wasDocked.current) setEntranceHeight(nav.current.getBoundingClientRect().height);
      const nextDocked = ownerWindow.scrollY > 80 && sentinel.current.getBoundingClientRect().top < 110;
      wasDocked.current = nextDocked;
      setDocked(nextDocked);
      let active = items[0]?.id;
      for (const item of items) {
        const target = ownerDocument.getElementById(item.id);
        if (target && target.getBoundingClientRect().top <= 185) active = item.id;
      }
      setActiveId(active);
    };
    update();
    ownerWindow.addEventListener('scroll', update, { passive: true });
    ownerWindow.addEventListener('resize', update);
    return () => {
      ownerWindow.removeEventListener('scroll', update);
      ownerWindow.removeEventListener('resize', update);
    };
  }, [items]);

  const follow = (event, item) => {
    const ownerDocument = event.currentTarget.ownerDocument;
    const target = ownerDocument.getElementById(item.id);
    if (!target) return;
    event.preventDefault();
    const reduced = ownerDocument.defaultView.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    target.setAttribute('tabindex', '-1');
    target.focus({ preventScroll: true });
    target.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
    setActiveId(item.id);
  };

  return <aside className={`hp-p4-toc-wrap${inline ? ' hp-p4-toc-wrap--inline' : ''}${docked ? ' hp-p4-toc-wrap--docked' : ''}${rail.present ? ' hp-p4-toc-wrap--supplemented' : ''}${rail.flow ? ' hp-p4-toc-wrap--flow' : ''}`} style={{ '--hp-toc-height': `${entranceHeight}px`, '--hp-toc-available-height': `${rail.height}px`, '--hp-rail-top': `${rail.top}px` }}>
    <div ref={sentinel} className="hp-p4-toc-sentinel" aria-hidden="true" />
    <nav ref={nav} className="hp-p4-toc" aria-label="Оглавление страницы">
      <p className="hp-p4-toc-title"><List size={16} aria-hidden="true" /> Оглавление</p>
      <div className="hp-p4-toc-items">{items.map(item => {
        const Icon = tocIcon(item);
        return <a key={item.id} href={`#${item.id}`} onClick={event => follow(event, item)} aria-current={activeId === item.id ? 'location' : undefined}>
          <Icon size={19} aria-hidden="true" /><span>{item.label}</span>
        </a>;
      })}</div>
    </nav>
    <div className="hp-p4-rail-supplement-slot" ref={setSupplementTarget} />
  </aside>;
}
