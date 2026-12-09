import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { personPhotoUrl, placeholderImageUrl } from '@/utils/media';
import { ForeignAgentMarker } from '../components/ForeignAgentNotice';
import PersonSocialLinks from '../components/PersonSocialLinks';
import RatingCard from '../components/RatingCard';
import PersonFacts from './PersonFacts';
import { ProfilePortrait, TeamTags, TeamTitle, useTimelineEntrance } from './TeamProfile';
import TeamProfileToc from './TeamProfileToc';
import './TeamProfile.css';
import './PersonProfilePage.css';
import { usePublicWindow } from '../utils/previewMode';

const MOBILE_LAYOUT = '(max-width: 900px)';

function PersonActions({ person, hasSocialLinks }) {
  return <div className="hp-person-actions">
    {hasSocialLinks && <section className="hp-person-socials" aria-labelledby="person-socials-title">
      <h2 id="person-socials-title">Соцсети</h2>
      <PersonSocialLinks links={person.social_links} className="hp-person-social-links" instagramFirst />
    </section>}
    <RatingCard entityType="person" entityId={person._id || person.id} illustrated />
  </div>;
}

export default function PersonProfilePage({ person, showPhoto, showFacts, showTags, hasSocialLinks, tocItems, relationsLoaded, children }) {
  const browserWindow = usePublicWindow();
  const page = useRef(null);
  const article = useRef(null);
  const [mobile, setMobile] = useState(() => browserWindow?.matchMedia?.(MOBILE_LAYOUT).matches ?? false);

  useEffect(() => {
    const media = browserWindow.matchMedia?.(MOBILE_LAYOUT);
    if (!media) return undefined;
    const update = event => setMobile(event.matches);
    if (media.addEventListener) media.addEventListener('change', update);
    else media.addListener?.(update);
    return () => {
      if (media.removeEventListener) media.removeEventListener('change', update);
      else media.removeListener?.(update);
    };
  }, [browserWindow]);

  const actions = <PersonActions key="actions" person={person} hasSocialLinks={hasSocialLinks} />;
  const toc = <TeamProfileToc key="toc" items={tocItems} article={article} page={page}
    layoutReady={relationsLoaded} manageFragmentScroll />;
  const photo = showPhoto && personPhotoUrl(person);

  return <div className="hp-team-profile-page hp-person-profile-page" ref={page}>
    <nav className="hp-team-crumbs" aria-label="Путь к странице">
      <ol>
        <li><Link to="/">Главная</Link><span aria-hidden="true">›</span></li>
        <li><Link to="/people">Люди</Link><span aria-hidden="true">›</span></li>
        <li aria-current="page">{person.title}</li>
      </ol>
    </nav>
    {showTags && <TeamTags tags={person.tags} label="Теги" />}
    <div className="hp-team-profile-body">
      <div className="hp-team-sidebar">
        <header className="hp-team-dossier">
          <TeamTitle title={person.title} id="person-title" marker={person.foreign_agent && <ForeignAgentMarker />} />
          {showPhoto && (
            <ProfilePortrait key={photo} source={photo} fallback={placeholderImageUrl(person)}
              alt={person.title} additionalPhotos={person.additional_photos} />
          )}
          {showFacts && <PersonFacts person={person} pilot />}
        </header>
        {mobile ? [toc, actions] : [actions, toc]}
      </div>
      <article className="hp-team-article hp-person-article" ref={article} aria-labelledby="person-title">
        {children}
      </article>
    </div>
  </div>;
}

export function PersonSection({ id, alias, title, hiddenTitle, children, sectionRef }) {
  const anchor = alias || id;
  return <section ref={sectionRef} id={anchor} data-person-section aria-labelledby={title ? `${anchor}-title` : undefined}>
    {alias && <span className="hp-team-anchor" id={id} />}
    {title && <h2 id={`${anchor}-title`} className={hiddenTitle ? 'sr-only' : undefined}>{title}</h2>}
    {children}
  </section>;
}

export function PersonTimeline({ id, alias, title, period, events, children }) {
  const timeline = useRef(null);
  useTimelineEntrance(timeline);
  return <PersonSection id={id} alias={alias} title={title} sectionRef={events.length ? timeline : undefined}>
    {period && <p className="hp-team-event-year">{period}</p>}
    {events.length ? <ol className="hp-person-events">
      {events.map(event => {
        const Year = /^\d{4}$/.test(event.date) ? 'time' : 'span';
        return <li key={event.id} id={event.id} data-toc-event>
          <span className="hp-team-event-mark" aria-hidden="true" />
          {event.date && <Year className="hp-team-event-year" dateTime={Year === 'time' ? event.date : undefined}>{event.date}</Year>}
          <h3>{event.title}</h3>
          {event.description}
        </li>;
      })}
    </ol> : children}
  </PersonSection>;
}
