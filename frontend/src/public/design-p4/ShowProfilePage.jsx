import { useMemo, useRef } from 'react';
import { Link } from 'react-router-dom';
import { contentImageUrl, isPlaceholderMedia, mediaUrl, orderedFacts, placeholderImageUrl } from '@/utils/media';
import CollapsibleCard from '../components/CollapsibleCard';
import ContentTable from '../components/ContentTable';
import ForeignAgentNotice from '../components/ForeignAgentNotice';
import RatingCard from '../components/RatingCard';
import RelatedArticles from '../components/RelatedArticles';
import RelatedNews from '../components/RelatedNews';
import { ProfilePortrait, TeamTags, TeamTitle } from './TeamProfile';
import TeamProfileToc from './TeamProfileToc';
import { buildShowProfile, showHtmlWithTables } from './showProfileContent';
import { usePublicPreview } from '../utils/previewMode';
import './TeamProfile.css';
import './ShowProfilePage.css';

function ShowFacts({ facts, order }) {
  const entries = orderedFacts(facts, order)
    .filter(([, value]) => ['string', 'number', 'boolean'].includes(typeof value) && String(value).trim());
  if (!entries.length) return null;
  return <section className="hp-team-facts" aria-labelledby="show-facts-title">
    <h2 id="show-facts-title">Сведения о шоу</h2>
    <dl>{entries.map(([label, value]) => <div key={label}>
      <dt>{label}</dt>
      <dd dangerouslySetInnerHTML={{ __html: String(value) }} />
    </div>)}</dl>
  </section>;
}

function ShowLinks({ links }) {
  if (!links) return null;
  const entries = [['Смотреть шоу', links.website], ['VK', links.vk], ['YouTube', links.youtube]]
    .filter(([, href]) => href);
  if (!entries.length) return null;
  return <nav className="hp-show-external" aria-label="Ссылки на шоу">
    {entries.map(([label, href]) => <a key={label} href={href} target="_blank" rel="noopener noreferrer">{label}</a>)}
  </nav>;
}

function ShowSeasonCards({ cards }) {
  if (!cards?.length) return null;
  return <ul className="hp-show-seasons">
    {cards.map(({ href, title, winner, note }) => <li key={href}>
      <Link to={href} className="hp-show-season-link">
        <span>{title}</span>
        {winner && <small>Победители — {winner}</small>}
        {note && <small>{note}</small>}
      </Link>
    </li>)}
  </ul>;
}

function ShowParticipants({ items }) {
  return <ul className="hp-show-participants">
    {items.map((person, index) => {
      const photo = !isPlaceholderMedia(person.photo) && mediaUrl(person.photo);
      return <li key={`${person.person_slug || person.name}-${index}`}>
        {photo && <img src={photo} alt="" width={42} height={42} loading="lazy" className="hp-show-participant-photo"
          onError={({ currentTarget }) => { currentTarget.hidden = true; }} />}
        <div>
          {person.person_url ? <Link to={person.person_url}>{person.name}</Link> : <span>{person.name}</span>}
          {person.facts?.length > 0 && <dl>
            {person.facts.map((fact, factIndex) => <div key={factIndex}>
              <dt>{fact.title}:</dt><dd>{fact.value}</dd>
            </div>)}
          </dl>}
        </div>
      </li>;
    })}
  </ul>;
}

function ShowRichText({ html, title }) {
  const markup = useMemo(() => showHtmlWithTables(html, title), [html, title]);
  return <div className="hp-team-prose hp-show-prose" dangerouslySetInnerHTML={{ __html: markup }} />;
}

function ShowBlock({ block, title, ModuleRenderer }) {
  const { html, module, disclosure } = block;
  let content;
  if (html !== undefined) content = <ShowRichText html={html} title={title} />;
  else if (module.type === 'participants') content = <ShowParticipants items={module.data.items} />;
  else if (module.type === 'table') content = <div className="hp-show-content-table">
    <ContentTable data={module.data} sortByVisibleText scrollLabel={disclosure || title} />
  </div>;
  else if (module.type === 'text_block') content = <ShowRichText html={module.data?.content ?? module.data?.content_html} title={disclosure || title} />;
  else return <ModuleRenderer module={module} />;

  return disclosure ? <div className="hp-show-disclosure">
    <CollapsibleCard title={disclosure}>{content}</CollapsibleCard>
  </div> : content;
}

function ShowSection({ section, ModuleRenderer }) {
  return <section id={section.id} aria-labelledby={`${section.id}-title`} data-team-section>
    {section.aliases.map(alias => <span className="hp-team-anchor" key={alias} id={alias} />)}
    <h2 id={`${section.id}-title`}>{section.title}</h2>
    <ShowSeasonCards cards={section.cards} />
    {section.blocks.map((block, index) => <ShowBlock key={block.module?.id || index} block={block}
      title={section.title} ModuleRenderer={ModuleRenderer} />)}
    {section.links.map(({ href, title }, index) => <div key={`${href}-${index}`} className="hp-show-child-link">
      {href.startsWith('/') ? <Link to={href}>{title}</Link> : <a href={href}>{title}</a>}
    </div>)}
  </section>;
}

export default function ShowProfilePage({ show, breadcrumbs, sidebarModules, contentModules, ModuleRenderer }) {
  const preview = usePublicPreview();
  const page = useRef(null);
  const article = useRef(null);
  const { intro, sections, seasonDetails } = useMemo(() => buildShowProfile(show, contentModules), [show, contentModules]);
  const hasModule = type => sidebarModules.some(module => module.type === type);
  const poster = hasModule('poster_photo') && contentImageUrl(show, show.poster);
  const showId = show._id || show.id;
  const contentId = showId || show.slug;

  return <div className="hp-team-profile-page hp-show-profile-page" ref={page}>
    <nav className="hp-team-crumbs" aria-label="Хлебные крошки">
      <ol>{breadcrumbs.map(({ label, path }, index) => path
        ? <li key={path}><Link to={path}>{label}</Link><span aria-hidden="true">›</span></li>
        : <li key={index} aria-current="page">{label}</li>)}</ol>
    </nav>
    {hasModule('tags_cloud') && <TeamTags tags={show.tags} label="Теги шоу" />}
    <div className="hp-team-profile-body">
      <div className="hp-team-sidebar">
        <header className="hp-team-dossier">
          <TeamTitle title={show.title} id="show-title" />
          {hasModule('poster_photo') && <ProfilePortrait key={poster} source={poster} fallback={placeholderImageUrl(show)} alt={show.title} />}
          {hasModule('facts_table') && <ShowFacts facts={show.facts} order={show.facts_order} />}
          {hasModule('social_links') && <ShowLinks links={show.social_links} />}
        </header>
        <RatingCard entityType="show" entityId={showId} illustrated />
        <TeamProfileToc items={sections} article={article} page={page} manageFragmentScroll />
      </div>
      <article className="hp-team-article hp-show-article" id="show-content" ref={article} aria-labelledby="show-title">
        {intro.map((block, index) => <ShowBlock key={block.module?.id || index} block={block} title={show.title} ModuleRenderer={ModuleRenderer} />)}
        {sections.map(section => <ShowSection key={section.id} section={section} ModuleRenderer={ModuleRenderer} />)}
        {seasonDetails.length > 0 && <section aria-labelledby="show-season-details-title">
          <h2 id="show-season-details-title">Подробности о сезонах</h2>
          {seasonDetails.map((block, index) => <ShowBlock key={block.module?.id || index} block={block}
            title="Подробности о сезонах" ModuleRenderer={ModuleRenderer} />)}
        </section>}
        <ForeignAgentNotice visible={show.foreign_agent_notice} notices={show.foreign_agent_notices} />
        <div className="hp-team-supplements">
          {!preview && <RelatedNews entityType="show" entityId={contentId} />}
          {!preview && <RelatedArticles contentType="show" contentId={contentId} compact />}
        </div>
      </article>
    </div>
  </div>;
}
