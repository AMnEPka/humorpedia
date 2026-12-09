import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { CalendarDays, MapPin, Share2, Trophy, UserRound, X } from 'lucide-react';
import { mediaUrl, placeholderImageUrl, teamLogoUrl } from '@/utils/media';
import { personHref, yearsLabel } from '../components/competitions/labels';
import RosterPortrait from '../components/competitions/RosterPortrait';
import useRating from '../hooks/useRating';
import { sharePage } from '../utils/share';
import { usePublicPreview } from '../utils/previewMode';
import { TagDisclosureButton, useTagDisclosure } from '../components/TagDisclosure';

const SCORES = Array.from({ length: 10 }, (_, index) => index + 1);
const scoreFormat = new Intl.NumberFormat('ru', { maximumFractionDigits: 2 });

export function TeamTags({ tags, label = 'Теги команды' }) {
  const disclosure = useTagDisclosure(tags || []);
  if (!tags?.length) return null;
  return <ul id={disclosure.listId} className="hp-team-tags hp-tag-list" data-expanded={disclosure.expanded} aria-label={label}>
    {tags.map((tag, index) => <li key={index} className="hp-tag-item"><TeamTag tag={tag} /></li>)}
    {tags.length > 3 && <li className={`hp-team-tag-toggle ${disclosure.toggleClassName}`}>
      <TagDisclosureButton count={tags.length} disclosure={disclosure} responsive={false} wrapContent />
    </li>}
  </ul>;
}

function TeamTag({ tag }) {
  return <Link to={`/tags/${encodeURIComponent(tag)}`}><span>{tag}</span></Link>;
}

export function TeamPortrait({ team }) {
  return <ProfilePortrait source={teamLogoUrl(team)} fallback={placeholderImageUrl(team)}
    alt={team.title} additionalPhotos={team.show_id ? undefined : team.additional_photos} />;
}

function ProfilePhoto({ photo, source, number, profileTitle }) {
  const dialog = useRef(null);
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" aria-label={`Открыть фотографию ${number}`} onClick={() => {
      dialog.current.showModal();
      setOpen(true);
    }}>
      <img src={mediaUrl(photo.thumbnail, source)} alt="" loading="lazy" />
    </button>
    <dialog ref={dialog} className="hp-profile-photo-dialog" aria-label={`Фотография ${number}`}
      onClose={() => setOpen(false)}>
      <button type="button" aria-label="Закрыть" onClick={() => dialog.current.close()}>
        <X size={20} aria-hidden="true" />
      </button>
      {open && <img src={source} alt={photo.alt || profileTitle} />}
      {photo.caption && <p>{photo.caption}</p>}
    </dialog>
  </>;
}

export function ProfilePortrait({ source, fallback, alt, additionalPhotos }) {
  const [image, setImage] = useState({ source, portrait: false });
  const photos = (additionalPhotos ?? []).slice(0, 2)
    .map(photo => ({ photo, source: mediaUrl(photo) }))
    .filter(entry => entry.source);
  return <figure className="hp-team-portrait" data-portrait={image.portrait}>
    <img src={image.source} alt={alt}
      onLoad={({ currentTarget: { naturalWidth, naturalHeight } }) => {
        setImage(previous => ({ ...previous, portrait: naturalWidth < naturalHeight * 0.9 }));
      }}
      onError={() => {
        if (image.source !== fallback) setImage({ source: fallback, portrait: false });
      }} />
    {photos.length > 0 && (
      <div className="hp-profile-photo-thumbnails" role="group" aria-label="Дополнительные фотографии">
        {photos.map(({ photo, source: photoSource }, index) => (
          <ProfilePhoto key={index} photo={photo} source={photoSource} number={index + 2} profileTitle={alt} />
        ))}
      </div>
    )}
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
      const details = member.details ?? [member.roles?.join(', '), yearsLabel(member)].filter(Boolean).join(' · ');
      return <li key={member._id || `${name}-${index}`}>
        <RosterPortrait member={member} />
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
  const yearOccurrences = new Map();

  return <div id="timeline" ref={timeline} className="hp-team-timeline" tabIndex={-1}>
    {modules.map(({ id, events }) => <ol key={id} id={`p4-team-timeline-${id}`} tabIndex={-1}>
      {events.map(({ year, title, description }, index) => {
        const Year = /^\d{4}$/.test(year) ? 'time' : 'span';
        const yearId = year ? `timeline-${year}` : undefined;
        const occurrence = (yearOccurrences.get(yearId) || 0) + 1;
        yearOccurrences.set(yearId, occurrence);
        return <li key={index} id={yearId && (occurrence === 1 ? yearId : `${yearId}-event-${occurrence}`)} tabIndex={-1}>
          <span className="hp-team-event-mark" aria-hidden="true" />
          <Year className="hp-team-event-year" dateTime={Year === 'time' ? year : undefined}>{year}</Year>
          {title && <h3>{title}</h3>}
          {description && <div className="hp-team-prose" dangerouslySetInnerHTML={{ __html: description }} />}
        </li>;
      })}
    </ol>)}
  </div>;
}
