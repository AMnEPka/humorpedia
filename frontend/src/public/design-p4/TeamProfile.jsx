import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { CalendarDays, ChevronDown, MapPin, Share2, Trophy, UserRound } from 'lucide-react';
import { isPlaceholderMedia, mediaUrl, placeholderImageUrl, teamLogoUrl } from '@/utils/media';
import { personHref, yearsLabel } from '../components/competitions/labels';
import useRating from '../hooks/useRating';
import { sharePage } from '../utils/share';
import { usePublicPreview } from '../utils/previewMode';

const SCORES = Array.from({ length: 10 }, (_, index) => index + 1);
const scoreFormat = new Intl.NumberFormat('ru', { maximumFractionDigits: 2 });

export function TeamTags({ tags, label = 'Теги команды' }) {
  const [expanded, setExpanded] = useState(false);
  if (!tags?.length) return null;
  return <ul className="hp-team-tags" data-expanded={expanded} aria-label={label}>
    {tags.slice(0, 3).map(tag => <li key={tag}><TeamTag tag={tag} /></li>)}
    {tags.length > 3 && <li className="hp-team-tag-toggle">
      <button type="button" aria-expanded={expanded} onClick={() => setExpanded(value => !value)}>
        <span>{expanded ? 'Свернуть теги' : 'Все теги'} <ChevronDown size={15} aria-hidden="true" /></span>
      </button>
    </li>}
    {tags.slice(3).map(tag => <li key={tag} className="hp-team-tag-extra"><TeamTag tag={tag} /></li>)}
  </ul>;
}

function TeamTag({ tag }) {
  return <Link to={`/tags/${encodeURIComponent(tag)}`}><span>{tag}</span></Link>;
}

export function TeamPortrait({ team }) {
  return <ProfilePortrait source={teamLogoUrl(team)} fallback={placeholderImageUrl(team)} alt={team.title} />;
}

export function ProfilePortrait({ source, fallback, alt }) {
  const [image, setImage] = useState({ source, portrait: false });
  return <figure className="hp-team-portrait" data-portrait={image.portrait}>
    <img src={image.source} alt={alt}
      onLoad={({ currentTarget: { naturalWidth, naturalHeight } }) => {
        setImage(previous => ({ ...previous, portrait: naturalWidth < naturalHeight * 0.9 }));
      }}
      onError={() => {
        if (image.source !== fallback) setImage({ source: fallback, portrait: false });
      }} />
  </figure>;
}

export function TeamTitle({ title, id = 'team-title', marker }) {
  const preview = usePublicPreview();
  const [message, setMessage] = useState('');
  const share = async () => {
    if (preview) return;
    setMessage('');
    try { if (await sharePage(title)) setMessage('Ссылка скопирована'); }
    catch { setMessage('Не удалось скопировать ссылку'); }
  };
  return <div className="hp-team-title">
    <h1 id={id}>{title}{marker}</h1>
    <button type="button" onClick={share} disabled={preview} aria-label="Поделиться" title="Поделиться">
      <Share2 size={20} strokeWidth={1.8} aria-hidden="true" />
    </button>
    <span role="status">{message}</span>
  </div>;
}

function factIcon(label) {
  if (/город/i.test(label)) return MapPin;
  if (/год основания|первое выступление/i.test(label)) return CalendarDays;
  if (/капитан|зв[её]зд/i.test(label)) return UserRound;
  return Trophy;
}

export function TeamProfileFacts({ entries }) {
  const facts = entries.filter(([, value]) => ['string', 'number', 'boolean'].includes(typeof value) && !/^\s*[-–—]?\s*$/.test(String(value)));
  if (!facts.length) return null;
  return <section className="hp-team-facts" aria-labelledby="team-facts-title">
    <h2 id="team-facts-title">Сведения о команде</h2>
    <dl>{facts.map(([key, value]) => {
      const label = key === 'city' ? 'Город' : key;
      const Icon = factIcon(label);
      return <div key={key}>
        <dt><Icon size={16} strokeWidth={1.7} aria-hidden="true" /><span>{label}</span></dt>
        <dd dangerouslySetInnerHTML={{ __html: String(value) }} />
      </div>;
    })}</dl>
  </section>;
}

export function TeamProfileRating({ teamId, showSummary }) {
  const { rating, loading, submitting, error, submitScore, readOnly } = useRating('team', teamId);
  const hasAverage = rating.average !== null && Number.isFinite(Number(rating.average));
  return <section className="hp-team-rating" aria-labelledby="team-rating-title">
    <h2 id="team-rating-title">Оценить страницу</h2>
    {showSummary && <p className="hp-team-rating-summary" aria-live="polite">
      {loading ? 'Загружаем рейтинг…' : hasAverage ? <>
        <strong>{scoreFormat.format(rating.average)} из 10</strong>
        {rating.votes_label && ` · ${rating.votes_label}`}
      </> : 'Пока нет оценок'}
    </p>}
    <div className="hp-team-scores" role="group" aria-label="Оценка от 1 до 10">
      {SCORES.map(value => <button key={value} type="button" aria-label={`Оценить на ${value} из 10`}
        aria-pressed={rating.my_score === value} disabled={readOnly || loading || submitting || !teamId}
        onClick={() => submitScore(value)}>
        <span className="hp-team-score-art" data-score={value} aria-hidden="true" />
        <span className="hp-team-score-number" aria-hidden="true">{value}</span>
      </button>)}
    </div>
    <p className="hp-team-rating-status" role="status">{submitting ? 'Сохраняем оценку…' : rating.my_score !== null ? `Ваша оценка: ${rating.my_score}` : null}</p>
    {error && <p className="hp-team-rating-error" role="alert">{error}</p>}
  </section>;
}

export function TeamMemberList({ members }) {
  return <ul className="hp-team-roster">
    {members.map((member, index) => {
      const name = member.person_name || member.person?.name;
      const href = personHref(member.person);
      const photo = mediaUrl(member.person?.photo, member.photo);
      const details = member.details ?? [member.roles?.join(', '), yearsLabel(member)].filter(Boolean).join(' · ');
      return <li key={member._id || `${name}-${index}`}>
        <span className="hp-team-member-marker" aria-hidden="true">
          {photo && !isPlaceholderMedia(photo) ? <img src={photo} alt="" width={36} height={36} loading="lazy"
            onError={({ currentTarget }) => { currentTarget.hidden = true; }} /> : !href ? '○' : ''}
        </span>
        <div>
          {href ? <Link to={href}>{name}</Link> : name}
          {details && <span>{details}</span>}
        </div>
      </li>;
    })}
  </ul>;
}

export function useTimelineEntrance(timeline) {
  useEffect(() => {
    const element = timeline.current;
    const window = element?.ownerDocument.defaultView;
    if (!element || !window?.IntersectionObserver || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return undefined;
    const observer = new window.IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      observer.disconnect();
      element.classList.add('hp-team-timeline-entered');
    }, { rootMargin: '0px 0px -24px 0px' });
    observer.observe(element);
    return () => observer.disconnect();
  }, [timeline]);
}

export function TeamTimeline({ modules }) {
  const timeline = useRef(null);
  useTimelineEntrance(timeline);

  return <div id="timeline" ref={timeline} className="hp-team-timeline" tabIndex={-1}>
    {modules.map(({ id, events }) => <ol key={id} id={`p4-team-timeline-${id}`} tabIndex={-1}>
      {events.map(({ year, title, description }, index) => {
        const Year = /^\d{4}$/.test(year) ? 'time' : 'span';
        return <li key={index} id={year ? `timeline-${year}` : undefined} tabIndex={-1}>
          <span className="hp-team-event-mark" aria-hidden="true" />
          <Year className="hp-team-event-year" dateTime={Year === 'time' ? year : undefined}>{year}</Year>
          {title && <h3>{title}</h3>}
          {description && <div className="hp-team-prose" dangerouslySetInnerHTML={{ __html: description }} />}
        </li>;
      })}
    </ol>)}
  </div>;
}
