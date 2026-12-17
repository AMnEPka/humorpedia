import { useRef } from 'react';
import { ChevronLeft, ChevronRight, Clapperboard, ListTree, Trophy, UsersRound } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import { StageSection, formatSeasonScore } from '../components/StageSection';
import { selectVisibleModules } from '../components/moduleSelection';
import { containsHTML, sanitizeHTML } from '../utils/sanitize';
import { seasonParticipantLabel, seasonTeamPath } from '../utils/seasonParticipant';
import { normalizeKvnStageName } from '@/utils/kvnGames';
import PilotTags from './PilotTags';
import { TeamTitle } from './TeamProfile';
import TeamProfileToc from './TeamProfileToc';
import './TeamProfile.css';
import './SeasonPilot.css';

function editorialSection(modules, titlePattern) {
  return modules.find(module => module.type === 'text_block' &&
    titlePattern.test(module.data?.title || module.title || '') && module.data?.content?.trim())?.data.content;
}

function SeasonFacts({ season, data, games }) {
  const facts = season.facts || {};
  const values = [
    ['Год', data.year || facts.Год],
    ['Номер сезона', facts['Номер сезона'] || facts.Сезон || data.season_number],
    ['Ведущий', facts.Ведущий || data.hosts?.join(', ') || data.host],
    ['Количество команд', facts['Количество команд'] || data.all_teams?.length],
    ['Количество игр', facts['Количество игр'] || games],
    ...Object.entries(facts).filter(([label]) => !['Год', 'Номер сезона', 'Сезон', 'Ведущий', 'Количество команд', 'Количество игр', 'Редакторы'].includes(label) &&
      !(label === 'Чемпионы' && data.winners?.length)),
  ].filter(([, value]) => value && String(value).trim());
  if (!values.length) return null;
  return <section className="hp-team-facts" aria-labelledby="season-facts-title">
    <h2 id="season-facts-title">Сведения о сезоне</h2>
    <dl>{values.map(([label, value]) => <div key={label}>
      <dt>{label}</dt>{containsHTML(String(value))
        ? <dd dangerouslySetInnerHTML={{ __html: sanitizeHTML(String(value)) }} />
        : <dd>{value}</dd>}
    </div>)}</dl>
  </section>;
}

function SeasonWinners({ winners, final, teamNames, teamData, finalLink }) {
  if (!winners.length) return null;
  const results = final?.games?.flatMap(game => game.teams || []) || [];
  return <div className="hp-season-winner" id="p4-season-winners">
    <span className="hp-season-winner-icon"><Trophy size={21} aria-hidden="true" /></span>
    <div>
      <h2>{winners.length === 1 ? 'Чемпион сезона' : 'Чемпионы сезона'}</h2>
      {winners.map((winner, index) => {
        const slug = typeof winner === 'string' ? winner : winner.slug;
        const path = seasonTeamPath(slug, teamData);
        const result = results.find(team => (slug && team.team_slug === slug) || (!slug && team.team_name === winner.name));
        const name = winner.name || result?.team_name || teamNames[slug]?.name || slug;
        const city = Object.hasOwn(winner, 'city') ? winner.city
          : result && Object.hasOwn(result, 'city') ? result.city : teamNames[slug]?.city;
        const score = formatSeasonScore(result?.total);
        const detail = [city && !name?.includes(`(${city})`) ? city : '', score ? `${score} балла в финале` : ''].filter(Boolean).join(' · ');
        return <div key={slug || index}>
          <p className="hp-season-winner-name">{path ? <Link to={path}>{name}</Link> : name}</p>
          {detail && <p className="hp-season-winner-detail">{detail}</p>}
        </div>;
      })}
    </div>
    {final && <a className="hp-season-final-link" href="#final" ref={finalLink}>К финалу <span aria-hidden="true">↓</span></a>}
  </div>;
}

function SeasonSection({ id, title, alias, children }) {
  return <section id={id} data-team-section aria-labelledby={`${id}-title`}>
    {alias && <span id={alias} className="hp-team-anchor" />}
    <h2 id={`${id}-title`} tabIndex={-1}>{title}</h2>
    {children}
  </section>;
}

function SeasonNeighbors({ previous, next }) {
  if (!previous && !next) return null;
  return <nav className="hp-season-neighbors" aria-label="Соседние сезоны">
    {previous && <Button variant="outline" asChild>
      <Link to={previous.to} aria-label={`Предыдущий сезон ${previous.year}`}>
        <ChevronLeft aria-hidden="true" />{previous.year}
      </Link>
    </Button>}
    {next && <Button variant="outline" asChild>
      <Link className="hp-season-next" to={next.to} aria-label={`Следующий сезон ${next.year}`}>
        {next.year}<ChevronRight aria-hidden="true" />
      </Link>
    </Button>}
  </nav>;
}

function removeInlineSeasonNavigation(html, previous, next) {
  // Old imports include a standalone “‹ сезон 2024” link before the editorial text.
  return (html || '').replace(
    /<p\b[^>]*>\s*<a\b[^>]*\bhref=(["'])([^"']+)\1[^>]*>\s*(?:&lt;|<|‹|←)?\s*сезон\s+\d{4}\s*(?:&gt;|>|›|→)?\s*<\/a>\s*<\/p>/giu,
    (paragraph, _quote, path) => path === previous?.to || path === next?.to ? '' : paragraph,
  ).trim();
}

export default function SeasonPilot({ season, leagueName, teamNames, previous, next, seasonsNav }) {
  const page = useRef(null);
  const article = useRef(null);
  const finalLink = useRef(null);
  const data = season.season_data;
  const { year, all_teams: teams = [], stages = [], winners = [], extra_sections: extras = [] } = data;
  const modules = selectVisibleModules(season.modules);
  const editorialOverview = editorialSection(modules, /^Сезон\s+(?:Высшей|Первой|Премьер|Международной|\d{4})/iu);
  const overview = removeInlineSeasonNavigation(editorialOverview || data.intro_html, previous, next);
  const participants = editorialSection(modules, /^Участники$/iu);
  const participantSummary = !participants && editorialOverview && !/первыми\s+участниками/iu.test(editorialOverview)
    ? data.intro_html?.match(/<p\b[^>]*>\s*Первыми\s+участниками[\s\S]*?<\/p>/iu)?.[0] : null;
  const participantsHtml = participants || participantSummary;
  const finalIndex = stages.findIndex(stage => /^\s*финал(?:$|[\s.:-])/iu.test(stage.name || ''));
  const final = stages[finalIndex];
  const title = leagueName && year ? `${leagueName} · сезон ${year}` : season.name || season.title;
  const facts = season.facts || {};
  const editors = !/редактор/iu.test(overview || '') && (facts.Редакторы || data.editors?.join(', '));
  const poster = season.poster?.url || (typeof season.poster === 'string' ? season.poster : '');
  const gameCount = stages.reduce((total, stage) => total + (stage.games?.length || 0), 0);
  const stageSections = stages.map((stage, index) => ({
    id: index === finalIndex ? 'final' : `season-stage-${index + 1}`, alias: `p4-season-stage-${index}`,
    title: normalizeKvnStageName(stage.name) || `Этап ${index + 1}`, icon: index === finalIndex ? Trophy : Clapperboard, stage,
  }));
  const extraSections = extras.flatMap((extra, index) => extra.title && extra.html ? [{
    id: `p4-season-extra-${index}`, title: extra.title, html: extra.html, icon: ListTree,
  }] : []);
  const toc = [
    ...(overview || editors ? [{ id: 'p4-season-about', title: 'О сезоне', icon: ListTree }] : []),
    ...(participantsHtml || teams.length ? [{ id: 'p4-season-teams', title: 'Участники', icon: UsersRound }] : []),
    ...stageSections, ...extraSections,
  ];
  const teamList = teams.length > 0 && <ul className="hp-season-participants">
    {teams.map((team, index) => {
      const slug = typeof team === 'string' ? team : team.slug;
      const label = seasonParticipantLabel(team, teamNames[slug]);
      const path = seasonTeamPath(slug, season.team_data);
      return <li key={`${slug || label}-${index}`}>
        {path ? <Link to={path}>{label}</Link> : label}
      </li>;
    })}
  </ul>;
  return <div className="hp-team-profile-page hp-season-profile-page" ref={page}>
    <nav className="hp-team-crumbs" aria-label="Хлебные крошки"><ol>
      <li><Link to="/">Главная</Link><span aria-hidden="true">›</span></li>
      {(season.breadcrumbs || []).map(crumb => <li key={crumb.full_path}>
        <Link to={`/${String(crumb.full_path || '').replace(/^\//, '')}`}>{crumb.title}</Link><span aria-hidden="true">›</span>
      </li>)}
      <li aria-current="page">{year ? `Сезон ${year}` : title}</li>
    </ol></nav>
    <PilotTags tags={season.tags} />
    <div className="hp-team-profile-body">
      <div className="hp-team-sidebar">
        <header className="hp-team-dossier" id="p4-season-overview">
          <TeamTitle title={title} id="season-title" />
          {poster && <figure className="hp-season-poster"><img src={poster} alt={season.poster?.alt || title} /></figure>}
          <SeasonFacts season={season} data={data} games={gameCount} />
        </header>
        <TeamProfileToc items={toc} article={article} page={page} manageFragmentScroll linkedAnchor={finalLink} />
      </div>
      <article className="hp-team-article" ref={article} aria-labelledby="season-title">
        <SeasonWinners winners={winners} final={final} teamNames={teamNames} teamData={season.team_data} finalLink={finalLink} />
        <SeasonNeighbors previous={previous} next={next} />
        {(overview || editors) && <SeasonSection id="p4-season-about" title="О сезоне">
          {overview && <div className="hp-team-prose" dangerouslySetInnerHTML={{ __html: sanitizeHTML(overview) }} />}
          {editors && <p>Редакторы: {editors}</p>}
        </SeasonSection>}
        {(participantsHtml || teams.length > 0) && <SeasonSection id="p4-season-teams" title="Участники">
          {participantsHtml && <div className="hp-team-prose" dangerouslySetInnerHTML={{ __html: sanitizeHTML(participantsHtml) }} />}
          {participants && teamList ? <details className="hp-season-all-teams"><summary>Все команды сезона</summary>{teamList}</details> : teamList}
        </SeasonSection>}
        {stageSections.map(({ id, alias, title: stageTitle, stage }) => <SeasonSection key={id} id={id} title={stageTitle} alias={alias}>
          <StageSection stage={stage} collapsible defaultOpen={id === 'final'} seasonHost={facts.Ведущий || data.host}
            teamData={season.team_data}
            protocolGameIds={season.protocol_game_ids?.[stages.indexOf(stage)] || []} />
        </SeasonSection>)}
        {extraSections.map(({ id, title: sectionTitle, html }) => <SeasonSection key={id} id={id} title={sectionTitle}>
          <div className="hp-team-prose" dangerouslySetInnerHTML={{ __html: sanitizeHTML(html) }} />
        </SeasonSection>)}
        {seasonsNav && <div className="hp-team-supplements">{seasonsNav}</div>}
      </article>
    </div>
  </div>;
}
