import { usePublicPreview } from '../utils/previewMode';
import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown, ChevronLeft, ChevronRight, Clapperboard, ListTree, Trophy, UserRound, UsersRound } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { isPlaceholderMedia, mediaUrl } from '@/utils/media';
import ForeignAgentNotice from '../components/ForeignAgentNotice';
import RatingCard from '../components/RatingCard';
import RelatedArticles from '../components/RelatedArticles';
import RelatedNews from '../components/RelatedNews';
import { publicApi } from '../utils/api';
import PilotTags from './PilotTags';
import { TeamTitle } from './TeamProfile';
import TeamProfileToc from './TeamProfileToc';
import { buildShowSeason, showSeasonMarkup, showSeasonNeighbors, showSeasonNumber } from './showSeasonContent';
import './TeamProfile.css';
import './SeasonPilot.css';
import './ShowSeasonPage.css';

const SECTION_ICONS = { overview: ListTree, teams: UsersRound, jury: UserRound, final: Trophy, records: Trophy };

function SeasonFacts({ facts }) {
  if (!facts.length) return null;
  return <section className="hp-team-facts" aria-labelledby="show-season-facts-title">
    <h2 id="show-season-facts-title">Сведения о сезоне</h2>
    <dl>{facts.map(({ label, value, richText }) => <div key={label}>
      <dt>{label}</dt>
      {richText ? <dd dangerouslySetInnerHTML={{ __html: value }} /> : <dd>{String(value)}</dd>}
    </div>)}</dl>
  </section>;
}

function SeasonWinner({ winner, finalLink }) {
  if (!winner) return null;
  return <div className="hp-season-winner">
    <span className="hp-season-winner-icon"><Trophy size={21} aria-hidden="true" /></span>
    <div>
      <h2>{winner.winners.length === 1 ? 'Чемпионы сезона' : 'Победители сезона'}</h2>
      <p className="hp-season-winner-name">
        {winner.winners.map(({ name, href }, index) => <Fragment key={name}>
          {index > 0 && ' и '}{href ? <Link to={href}>{name}</Link> : name}
        </Fragment>)}
      </p>
      {winner.result && <p className="hp-season-winner-detail">{winner.result}</p>}
    </div>
    <a href="#final" ref={finalLink} className="hp-season-final-link">К финалу <span aria-hidden="true">↓</span></a>
  </div>;
}

function NeighborLinks({ previous, next }) {
  if (!previous && !next) return null;
  return <nav className="hp-season-neighbors" aria-label="Соседние сезоны">
    {previous && <Button variant="outline" asChild>
      <Link to={previous.to} aria-label={`Предыдущий сезон, ${previous.number}-й`}>
        <ChevronLeft aria-hidden="true" />{previous.number}-й сезон
      </Link>
    </Button>}
    {next && <Button variant="outline" asChild>
      <Link className="hp-season-next" to={next.to} aria-label={`Следующий сезон, ${next.number}-й`}>
        {next.number}-й сезон<ChevronRight aria-hidden="true" />
      </Link>
    </Button>}
  </nav>;
}

function SeasonProse({ html, label }) {
  const markup = useMemo(() => showSeasonMarkup(html, label), [html, label]);
  return <div className="hp-team-prose hp-show-season-prose" dangerouslySetInnerHTML={{ __html: markup }} />;
}

function SeasonGame({ game, initialOpen }) {
  const [open, setOpen] = useState(initialOpen);
  const [mounted, setMounted] = useState(initialOpen);
  return <details className="hp-season-game" open={open} onToggle={event => {
    const expanded = event.currentTarget.open;
    setOpen(expanded);
    if (expanded) setMounted(true);
  }}>
    <summary>
      <span><strong>{game.title}</strong>{game.date && <small>{game.date}</small>}</span>
      {game.score && <span className="hp-season-game-score"><strong>{game.score}</strong></span>}
      <ChevronDown size={17} aria-hidden="true" />
    </summary>
    {mounted && game.html && <div className="hp-season-game-detail"><SeasonProse html={game.html} label={game.title} /></div>}
  </details>;
}

export default function ShowSeasonPage({ show, path, breadcrumbs, sidebarModules, contentModules, ModuleRenderer }) {
  const preview = usePublicPreview();
  const page = useRef(null);
  const article = useRef(null);
  const finalLink = useRef(null);
  const [siblings, setSiblings] = useState([]);
  const { sections, facts, winner, previousSeasons, extraModules } = useMemo(() => buildShowSeason(show, contentModules), [show, contentModules]);
  const number = showSeasonNumber(path);
  const shortTitle = number ? `${number}-й сезон` : show.title;
  const parent = breadcrumbs.length > 3 ? breadcrumbs.at(-2) : null;
  const title = parent && number ? `${parent.label} · ${shortTitle}` : show.title;
  const parentPath = path.slice(0, path.lastIndexOf('/'));
  const { previous, next } = showSeasonNeighbors(siblings, path);
  const hasModule = type => sidebarModules.some(module => module.type === type);
  const poster = hasModule('poster_photo') && !isPlaceholderMedia(show.poster) ? mediaUrl(show.poster) : null;
  const showId = show._id || show.id;
  const contentId = showId || show.slug;

  useEffect(() => {
    // The parent by-path endpoint projects lightweight child metadata and applies public visibility.
    let active = true;
    publicApi.getShowByPath(parentPath)
      .then(({ data }) => { if (active) setSiblings(data.children || []); })
      .catch(() => {});
    return () => { active = false; };
  }, [parentPath]);

  const toc = sections.map(({ id, title }) => ({ id, title, icon: SECTION_ICONS[id] || Clapperboard }));
  return <div className="hp-team-profile-page hp-season-profile-page hp-show-season-page" ref={page}>
    <nav className="hp-team-crumbs" aria-label="Хлебные крошки">
      <ol>{breadcrumbs.map(({ label, path }) => path
        ? <li key={path}><Link to={path}>{label}</Link><span aria-hidden="true">›</span></li>
        : <li key="current" aria-current="page">{shortTitle}</li>)}</ol>
    </nav>
    {hasModule('tags_cloud') && <PilotTags tags={show.tags} />}
    <div className="hp-team-profile-body">
      <div className="hp-team-sidebar">
        <header className="hp-team-dossier">
          <TeamTitle title={title} id="show-season-title" />
          {poster && <figure className="hp-show-season-poster">
            <img src={poster} alt={show.poster?.alt || title} onError={({ currentTarget }) => { currentTarget.parentElement.hidden = true; }} />
          </figure>}
          <SeasonFacts facts={facts} />
          {hasModule('social_links') && show.social_links && ['website', 'vk', 'youtube'].some(key => show.social_links[key]) &&
            <nav className="hp-show-external" aria-label="Ссылки на сезон">
              {Object.entries({ website: 'Смотреть сезон', vk: 'VK', youtube: 'YouTube' }).map(([key, label]) =>
                show.social_links[key] && <a key={key} href={show.social_links[key]} target="_blank" rel="noopener noreferrer">{label}</a>)}
            </nav>}
        </header>
        <RatingCard entityType="show" entityId={showId} illustrated />
        <TeamProfileToc items={toc} article={article} page={page} manageFragmentScroll linkedAnchor={finalLink} />
      </div>
      <article className="hp-team-article hp-show-season-article" id="season-content" ref={article} aria-labelledby="show-season-title">
        <SeasonWinner winner={winner} finalLink={finalLink} />
        <NeighborLinks previous={previous} next={next} />
        {sections.map(({ id, title, html, games, date, alias }) => <section key={id} id={id} data-team-section aria-labelledby={`${id}-title`}>
          {alias && <span id={alias} className="hp-team-anchor" />}
          <h2 id={`${id}-title`}>{title}</h2>
          {date && <p className="hp-show-season-date">{date}</p>}
          {html && <SeasonProse html={html} label={title} />}
          {games.map((game, index) => <SeasonGame key={`${game.title}-${index}`} game={game} initialOpen={id === 'final'} />)}
        </section>)}
        {previousSeasons && <section aria-labelledby="previous-show-seasons-title">
          <h2 id="previous-show-seasons-title">Предыдущие сезоны</h2>
          <SeasonProse html={previousSeasons} label="Предыдущие сезоны" />
        </section>}
        {extraModules.map((module, index) => <ModuleRenderer key={module.id || index} module={module} />)}
        {show.children?.some(child => child.full_path || child.slug) && <section aria-labelledby="show-season-children">
          <h2 id="show-season-children">Разделы</h2>
          <ul>{show.children.filter(child => child.full_path || child.slug).map(child => <li key={child.full_path || child.slug}>
            <Link to={`/shows/${child.full_path || child.slug}`}>{child.title || child.name || child.slug}</Link>
          </li>)}</ul>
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
