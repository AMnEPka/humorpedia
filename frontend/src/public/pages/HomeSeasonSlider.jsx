import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronLeft, ChevronRight, Pause, Play, Trophy } from 'lucide-react';

export default function HomeSeasonSlider({ seasons }) {
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [hidden, setHidden] = useState(() => document.hidden);
  const [reduced, setReduced] = useState(() => Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches));
  const touch = useRef(null);
  const multiple = seasons.length > 1;
  const move = step => setIndex(current => (current + step + seasons.length) % seasons.length);
  useEffect(() => {
    const media = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    const visibility = () => setHidden(document.hidden);
    const preference = () => setReduced(Boolean(media?.matches));
    document.addEventListener('visibilitychange', visibility);
    media?.addEventListener?.('change', preference);
    return () => { document.removeEventListener('visibilitychange', visibility); media?.removeEventListener?.('change', preference); };
  }, []);
  useEffect(() => {
    if (!multiple || paused || hovered || focused || hidden || reduced) return undefined;
    const timer = window.setInterval(() => setIndex(current => (current + 1) % seasons.length), 8000);
    return () => window.clearInterval(timer);
  }, [multiple, paused, hovered, focused, hidden, reduced, seasons.length]);
  if (!seasons.length) return null;
  return <section className="hp-home-seasons" aria-label="Сезоны проектов" aria-roledescription="карусель"
    onMouseEnter={() => setHovered(true)} onMouseLeave={() => setHovered(false)}
    onFocus={() => setFocused(true)} onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false); }}
    onTouchStart={event => { if (event.touches.length === 1) touch.current = { x: event.touches[0].clientX, y: event.touches[0].clientY }; }}
    onTouchCancel={() => { touch.current = null; }}
    onTouchEnd={event => {
      if (!touch.current || !multiple || !event.changedTouches.length) return;
      const dx = event.changedTouches[0].clientX - touch.current.x;
      const dy = event.changedTouches[0].clientY - touch.current.y;
      touch.current = null;
      if (Math.abs(dx) > 45 && Math.abs(dx) > Math.abs(dy) * 1.5) move(dx < 0 ? 1 : -1);
    }}>
    <div className="hp-home-season-slides" aria-live={paused || reduced ? 'polite' : 'off'}>
      {seasons.map((season, position) => <div key={season.path} className="hp-home-season-slide" role="group" aria-roledescription="слайд" aria-label={`${position + 1} из ${seasons.length}`} hidden={position !== index % seasons.length} inert={position !== index % seasons.length} aria-hidden={position !== index % seasons.length}>
        <Trophy className="hp-home-season-icon" size={30} aria-hidden="true" />
        <div className="hp-home-season-summary"><h2><Link to={season.path}>{season.title}</Link></h2><p>{season.summary}</p></div>
        <nav aria-label={`Разделы: ${season.title}`}>{season.links.map(link => <Link key={link.path} to={link.path}>{link.label}</Link>)}</nav>
      </div>)}
    </div>
    {multiple && <div className="hp-home-season-controls">
      <button type="button" onClick={() => move(-1)} aria-label="Предыдущий проект"><ChevronLeft size={18} /></button>
      <button type="button" onClick={() => { if (paused) setFocused(false); setPaused(value => !value); }} aria-pressed={paused} aria-label={paused ? 'Продолжить смену проектов' : 'Приостановить смену проектов'}>{paused ? <Play size={16} /> : <Pause size={16} />}</button>
      <button type="button" onClick={() => move(1)} aria-label="Следующий проект"><ChevronRight size={18} /></button>
    </div>}
  </section>;
}
