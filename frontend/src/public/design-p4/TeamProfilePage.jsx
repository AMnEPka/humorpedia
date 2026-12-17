import { useRef } from 'react';
import { Link } from 'react-router-dom';
import { TeamGames, TeamSeasonResults, useTeamSeasons } from '../components/competitions/TeamParticipations';
import RatingCard from '../components/RatingCard';
import RelatedArticles from '../components/RelatedArticles';
import RelatedNews from '../components/RelatedNews';
import { isTeamProjectsModule, TeamProjectsContent } from '../components/TeamProjects';
import { rosterHtml } from '../components/competitions/TeamRoster';
import { hideBrokenRosterPortrait } from '../components/competitions/RosterPortrait';
import { usePublicPreview } from '../utils/previewMode';
import { htmlToText } from '@/utils/htmlText';
import {
  TeamMemberList, TeamPortrait, TeamProfileFacts, TeamTags, TeamTimeline, TeamTitle,
} from './TeamProfile';
import TeamProfileToc from './TeamProfileToc';
import ProfileAdSlot from './ProfileAdSlot';
import './TeamProfile.css';

const moduleTitle = module => String(module.data?.title ?? module.title ?? '').trim();
const moduleBody = module => String(module.data?.content || '').trim();
const meaningfulHtml = html => /<(?:img|video|iframe|audio|embed|object)\b/i.test(html) ||
  Boolean(htmlToText(html).trim());

function RichText({ id, html, className = '' }) {
  return <div id={id} className={`hp-team-prose${className ? ` ${className}` : ''}`} onErrorCapture={hideBrokenRosterPortrait}
    dangerouslySetInnerHTML={{ __html: html }} />;
}

function TeamSection({ id, title, aliases = [], children }) {
  return <section id={id} aria-labelledby={`${id}-title`} data-team-section>
    {[...new Set(aliases)].filter(alias => alias !== id).map(alias => <span id={alias} key={alias} className="hp-team-anchor" />)}
    <h2 id={`${id}-title`} tabIndex={-1}>{title}</h2>
    {children}
  </section>;
}

function TeamOtherProjects({ items, manual }) {
  return <TeamProjectsContent items={items} manualModules={manual} />;
}

function StructuredRoster({ members }) {
  return <>
    {members.current?.length > 0 && <TeamMemberList members={members.current} />}
    {members.former?.length > 0 && <div className="hp-team-former">
      <h3>Бывшие участники</h3>
      <TeamMemberList members={members.former} />
    </div>}
  </>;
}

function getTeamContent(modules, team, members) {
  const text = modules.filter(module => module.type === 'text_block' && meaningfulHtml(moduleBody(module)));
  const rosterIds = new Set(members?.roster_blocks?.map(block => block.module_id) || []);
  const roster = text.filter(module => rosterIds.has(module.id) || /^состав(?:\s|$)/i.test(moduleTitle(module)));
  const isShowTeam = Boolean(team.show_id);
  // Вступление КВН находится до редакционных разделов, а не в первом попавшемся продолжении.
  let lead = isShowTeam ? text.find(module => !moduleTitle(module)) : undefined;
  if (!isShowTeam) {
    for (const module of modules) {
      if (module.type === 'timeline') continue;
      if (module.type !== 'text_block') break;
      if (!meaningfulHtml(moduleBody(module))) continue;
      const title = moduleTitle(module);
      if ((!title || /^о\s+команде$/i.test(title)) && !roster.includes(module)) lead = module;
      break;
    }
  }
  const history = [];
  let inHistory = false;
  for (const module of isShowTeam ? text : modules) {
    // Хронология выносится наверх и не разрывает соседний исторический текст.
    if (module.type === 'timeline') continue;
    if (module.type !== 'text_block') {
      inHistory = false;
      continue;
    }
    if (!meaningfulHtml(moduleBody(module))) continue;
    const title = moduleTitle(module);
    if (!isShowTeam && roster.includes(module)) {
      inHistory = false;
      continue;
    }
    if (title) inHistory = /^история(?:\s|$)/i.test(title);
    if (inHistory && (title || !isShowTeam)) history.push(module);
  }
  const projects = team.show_id ? [] : text.filter(isTeamProjectsModule);
  const timelines = modules.filter(module => module.type === 'timeline')
    .map(({ id, data }) => ({
      id, events: (data?.events || data?.items || []).filter(event => event.year || event.title || event.description),
    }))
    .filter(module => module.events.length > 0);

  const firstRoster = roster[0];
  const otherRosters = roster.slice(1);
  const covered = new Set([lead, firstRoster, ...otherRosters, ...history, ...projects]);
  const extras = text.filter(module => !covered.has(module));
  return { lead, firstRoster, otherRosters, history, projects, timelines, extras };
}

function rosterExtra(module, members) {
  const html = moduleBody(module);
  const heading = /^\s*<h[2-4][^>]*>(.*?)<\/h[2-4]>\s*/is.exec(html);
  if (!heading) return { title: moduleTitle(module), html };
  const title = htmlToText(heading[1]).trim().replace(/:$/, '') || moduleTitle(module);
  const body = html.slice(heading[0].length);
  const list = /^<ul>\s*([\s\S]*?)\s*<\/ul>$/i.exec(body);
  if (!list) return { title, html: body };
  const item = /<li>\s*<a href=["']\/people\/([^/"'#?]+)["']>([^<&]+)<\/a>([^<&]*)<\/li>/gi;
  const rows = [...list[1].matchAll(item)];
  // Добавляем фото к простому списку, сохраняя редакционные подписи.
  if (!rows.length || list[1].replace(item, '').trim()) return { title, html: body };
  const bySlug = new Map([...(members?.current || []), ...(members?.former || [])]
    .filter(member => member.person?.slug).map(member => [member.person.slug, member.person]));
  return { title, html: body, members: rows.map(([, slug, name, details]) => ({
    person_name: name.trim(), person: bySlug.get(slug) || { slug },
    details: details.trim().replace(/^[–—-]\s*/, ''),
  })) };
}

export default function TeamProfilePage({ team, members, modules, factEntries, showPhoto, showTags, crumbs, teamProjects, sidebarExtras, ModuleRenderer }) {
  const preview = usePublicPreview();
  const page = useRef(null);
  const article = useRef(null);
  const teamId = team._id || team.id;
  const seasons = useTeamSeasons(teamId);
  const isShowTeam = Boolean(team.show_id);
  const {
    lead, firstRoster, otherRosters, history, projects, timelines, extras,
  } = getTeamContent(modules, team, members);
  const otherRosterIds = new Set(otherRosters.map(module => module.id));
  const primaryMember = member => member.roster_section
    ? member.source_ref === firstRoster?.id
    : member.source === 'manual' || !otherRosterIds.has(member.source_ref);
  const primaryMembers = {
    current: members?.current?.filter(primaryMember) || [],
    former: members?.former?.filter(primaryMember) || [],
  };
  const structured = primaryMembers.current.length > 0 || primaryMembers.former.length > 0;
  const rosterBlock = members?.roster_blocks?.find(block => block.module_id === firstRoster?.id);
  const useStructuredRoster = structured && (!firstRoster || rosterBlock?.complete);
  const hasHistory = meaningfulHtml(team.history) || history.length > 0 || (isShowTeam && timelines.length > 0);
  const chronology = timelines.length > 0 ? <TeamTimeline modules={timelines}
    aliases={!isShowTeam && !hasHistory ? ['history', 'p4-team-history'] : []} /> : null;
  const results = <TeamSeasonResults seasons={seasons} teamName={team.name || team.title} />;
  const gamesSection = !isShowTeam && seasons.length > 0
    ? { id: 'results', title: 'Игры и сезоны', aliases: ['section-participations', 'season-results'] }
    : null;
  const sections = [];

  if (firstRoster || structured) sections.push({
    id: 'roster', title: moduleTitle(firstRoster || {}) || 'Состав команды', aliases: firstRoster ? [`section-${firstRoster.id}`] : [],
    content: useStructuredRoster ? <StructuredRoster members={primaryMembers} />
      : <RichText html={rosterHtml(moduleBody(firstRoster), members, firstRoster?.id)} className="team-roster-text" />,
  });
  if (hasHistory || (isShowTeam && seasons.length > 0)) sections.push({
    id: 'history', title: 'История команды',
    aliases: ['p4-team-history', ...history.filter(moduleTitle).map(module => `section-${module.id}`)],
    content: <>
      {meaningfulHtml(team.history) && <RichText html={team.history} />}
      {history.map(module => <RichText key={module.id}
        id={moduleTitle(module) ? undefined : `section-${module.id}`} html={moduleBody(module)} />)}
      {isShowTeam && chronology}
      {isShowTeam && results}
    </>,
  });
  if (!isShowTeam && (teamProjects.length || projects.length)) sections.push({
    id: 'projects', title: 'Сторонние проекты',
    aliases: ['section-team-projects', ...projects.map(module => `section-${module.id}`)],
    content: <TeamOtherProjects items={teamProjects} manual={projects} />,
  });
  const extraModules = [...otherRosters, ...extras].sort((a, b) => (a.order || 0) - (b.order || 0));
  const extraSections = extraModules.map(module => {
    const rosterBlock = members?.roster_blocks?.find(block => block.module_id === module.id);
    const sectionMembers = {
      current: members?.current?.filter(member => member.source_ref === module.id) || [],
      former: members?.former?.filter(member => member.source_ref === module.id) || [],
    };
    if (rosterBlock?.roster_section && rosterBlock.complete && (sectionMembers.current.length || sectionMembers.former.length)) {
      return { id: `section-${module.id}`, title: moduleTitle(module), content: <StructuredRoster members={sectionMembers} /> };
    }
    const { title, html, members: extraMembers } = otherRosters.includes(module)
      ? rosterExtra(module, members) : { title: moduleTitle(module), html: moduleBody(module) };
    return {
      id: `section-${module.id}`, title,
      content: extraMembers?.length ? <TeamMemberList members={extraMembers} />
        : <RichText html={otherRosters.includes(module) ? rosterHtml(html, members, module.id) : html}
          className={otherRosters.includes(module) ? 'team-roster-text' : ''} />,
    };
  });
  const adjacentRosterIds = new Set(isShowTeam && rosterBlock?.roster_section
    ? (members.roster_blocks || []).filter(block => block.roster_section).map(block => `section-${block.module_id}`) : []);
  const richModules = modules.filter(module => module.type !== 'text_block' && module.type !== 'timeline');
  const extraRosterIds = new Set(otherRosters.map(module => `section-${module.id}`));
  const standaloneSections = new Map(extraSections.filter(section => !extraRosterIds.has(section.id))
    .map(section => [section.id, section]));
  const standaloneContent = modules.flatMap(module => {
    const section = standaloneSections.get(`section-${module.id}`);
    if (section) return [section];
    return richModules.includes(module) ? [{ id: module.id, module }] : [];
  });
  const kvnSections = [
    ...sections.filter(section => section.id === 'roster'),
    ...extraSections.filter(section => extraRosterIds.has(section.id)),
    ...sections.filter(section => section.id !== 'roster'),
  ];
  const displayed = isShowTeam ? [
    ...sections.slice(0, 1), ...extraSections.filter(section => adjacentRosterIds.has(section.id)),
    ...sections.slice(1), ...extraSections.filter(section => !adjacentRosterIds.has(section.id)),
  ] : [...kvnSections, ...standaloneContent];
  const toc = isShowTeam ? displayed.filter(section => section.title)
    : [...kvnSections.filter(section => section.title), ...(gamesSection ? [gamesSection] : [])];
  const fallbackLead = team.description || team.seo?.meta_description;

  return <div className="hp-team-profile-page" ref={page}>
    <nav className="hp-team-crumbs" aria-label="Хлебные крошки">
      <ol>
        {[{ title: 'Главная', path: '/' }, ...crumbs].map(({ title, path }) => <li key={path}>
          <Link to={path}>{title}</Link><span aria-hidden="true">›</span>
        </li>)}
        <li aria-current="page">{team.title}</li>
      </ol>
    </nav>
    {showTags && <TeamTags tags={team.tags} />}
    <div className="hp-team-profile-body">
      <div className="hp-team-sidebar">
        <header className="hp-team-dossier">
          <TeamTitle title={team.title} />
          {showPhoto && <TeamPortrait team={team} />}
          <TeamProfileFacts entries={factEntries} />
        </header>
        <RatingCard entityType="team" entityId={teamId} illustrated />
        <TeamProfileToc items={toc} article={article} page={page} manageFragmentScroll />
      </div>
      <article className="hp-team-article" id="team-content" ref={article} aria-labelledby="team-title"
        data-team-type={isShowTeam ? undefined : 'kvn'}>
        {lead ? <RichText id={!isShowTeam && moduleTitle(lead) ? `section-${lead.id}` : undefined}
          html={moduleBody(lead)} className="hp-team-lead" /> :
          fallbackLead && <p className="hp-team-lead">{fallbackLead}</p>}
        {!preview && <ProfileAdSlot />}
        {!isShowTeam && chronology}
        {displayed.map(({ id, title, aliases, content, module }) => module
          ? <ModuleRenderer key={id} module={module} />
          : title ? <TeamSection key={id} id={id} title={title} aliases={aliases}>{content}</TeamSection>
            : <div key={id} id={id} className="hp-team-unheaded">{content}</div>)}
        {isShowTeam && richModules.map(module => <ModuleRenderer key={module.id} module={module} />)}
        {gamesSection && <TeamSection {...gamesSection}>
          <TeamGames seasons={seasons} headingId="results-title" teamName={team.name || team.title} />
        </TeamSection>}
        <div className="hp-team-supplements">
          {!preview && <RelatedNews entityType="team" entityId={teamId || team.slug} />}
          {sidebarExtras}
          {!preview && <RelatedArticles contentType="team" contentId={teamId || team.slug} />}
        </div>
      </article>
    </div>
  </div>;
}
