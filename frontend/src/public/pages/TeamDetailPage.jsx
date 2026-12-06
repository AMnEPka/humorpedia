import { rosterHtml } from '../components/competitions/TeamRoster';
import { hideBrokenRosterPortrait } from '../components/competitions/RosterPortrait';
import { PublicPreviewProvider } from '../utils/previewMode';
import { TeamTimeline } from '../design-p4/TeamProfile';
import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect, useMemo, useRef } from 'react';
import { useParams, useLocation, useNavigate, Link } from 'react-router-dom';
import { Users, Trophy, Share2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import publicApi from '../utils/api';
import { usePageTitle } from '@/utils/pageTitle';
import CommonModuleRenderer from '../components/ModuleRenderer';
import { selectPageModules } from '../components/moduleSelection';
import PageLoading from '../components/PageLoading';
import { teamPageTitle, teamSubtitle } from '@/utils/teams';
import TeamProfilePage from '../design-p4/TeamProfilePage';
import { TEAM_PROJECTS_TITLE, hasManualTeamProjects, isTeamProjectsModule } from '../components/TeamProjects';
const EMPTY_PREVIEW_RELATIONS = [];
function teamMembersFromPreviewRelations(relations = []) {
  const memberships = relations.filter(relation => relation.kind === 'membership').map((relation, index) => ({
    _id: relation.id || `preview-membership-${index}`,
    person: relation.target?.slug ? {
      slug: relation.target.slug,
      name: relation.name
    } : null,
    person_name: relation.name,
    roles: Array.isArray(relation.roles) ? relation.roles : [],
    from_year: relation.from_year,
    to_year: relation.to_year
  }));
  return {
    current: memberships.filter(member => !member.to_year),
    former: memberships.filter(member => Boolean(member.to_year)),
    total: memberships.length,
    roster_blocks: []
  };
}

// Старый модуль «Список игр команды» (HTML-таблица из season_data) — вместо него блок «Телевизионные лиги КВН»
const isGamesTableModule = m => m.type === 'text_block' && (m.data?.title || '').trim().toLowerCase().startsWith('список игр команды');
export function teamTocItems(modules = [], mode = 'auto', projectsVisible = false) {
  const effectiveMode = mode === 'auto' ? 'sections' : mode;
  if (effectiveMode === 'timeline') {
    const timelineModule = modules.find(m => m.type === 'timeline');
    const events = timelineModule?.data?.events || timelineModule?.data?.items || [];
    return events.map(item => ({
      id: `timeline-${item.year}`,
      label: item.year,
      title: item.title
    }));
  }
  const items = [];
  let projectsAdded = false;
  for (const module of modules) {
    if (isTeamProjectsModule(module)) {
      if (projectsVisible && !projectsAdded) {
        items.push({
          id: 'section-team-projects',
          label: TEAM_PROJECTS_TITLE,
          title: TEAM_PROJECTS_TITLE
        });
        projectsAdded = true;
      }
      continue;
    }
    if (module.type === 'text_block' && module.data?.title) {
      items.push({
        id: `section-${module.id}`,
        label: module.data.title,
        title: module.data.title
      });
    }
  }
  if (projectsVisible && !projectsAdded) {
    items.push({
      id: 'section-team-projects',
      label: TEAM_PROJECTS_TITLE,
      title: TEAM_PROJECTS_TITLE
    });
  }
  return items;
}

// Table of Contents component for teams

// Команда КВН (/kvn/teams/:slug) или команда шоу (/shows/{шоу}/teams/{slug} — showTeamPath из ShowDetailPage)
function TeamPage({
  showTeamPath = null,
  preview = false,
  previewDocument = null,
  previewRelations = EMPTY_PREVIEW_RELATIONS
}) {
  const {
    slug
  } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const latestLocation = useRef(location);
  const [team, setTeam] = useState(previewDocument);
  const [members, setMembers] = useState(null);
  const [teamProjects, setTeamProjects] = useState([]);
  const [loading, setLoading] = useState(!preview);
  const [error, setError] = useState('');
  usePageTitle(teamPageTitle(team) || (loading ? 'Команда' : error ? 'Команда не найдена' : 'Команда'), {
    enabled: !preview
  });
  usePublicPageReady({
    loading,
    error,
    enabled: !preview
  });
  useEffect(() => {
    latestLocation.current = location;
  }, [location]);
  useEffect(() => {
    if (preview) {
      setTeam(previewDocument);
      setMembers(teamMembersFromPreviewRelations(previewRelations));
      setTeamProjects([]);
      setLoading(false);
      setError('');
      return undefined;
    }
    let active = true;
    const fetchTeam = async () => {
      setLoading(true);
      setError('');
      try {
        const res = showTeamPath ? await publicApi.getTeamByPath(showTeamPath) : await publicApi.getTeam(slug);
        if (active) setTeam(res.data);
      } catch (err) {
        if (!active) return;
        setTeam(null);
        if (!showTeamPath && err.response?.status === 404) {
          try {
            const currentLocation = latestLocation.current;
            const {
              data
            } = await publicApi.lookupRedirect(currentLocation.pathname);
            const target = data?.new_path;
            if (active && data?.found && target?.startsWith('/kvn/teams/') && target !== currentLocation.pathname) {
              const {
                search,
                hash
              } = latestLocation.current;
              navigate({
                pathname: target,
                search,
                hash
              }, {
                replace: true
              });
              return;
            }
          } catch {/* Keep the ordinary missing-team screen when lookup is unavailable. */}
        }
        if (active) setError('Команда не найдена');
      } finally {
        if (active) setLoading(false);
      }
    };
    fetchTeam();
    return () => {
      active = false;
    };
  }, [slug, showTeamPath, preview, previewDocument, previewRelations, navigate]);

  // Составы и турниры — по _id: slug команды шоу уникален только внутри шоу
  const teamKey = team?._id;
  useEffect(() => {
    if (preview) return undefined;
    if (!teamKey) return undefined;
    let cancelled = false;
    setMembers(null);
    publicApi.getTeamMembers(teamKey).then(res => {
      if (!cancelled) setMembers(res.data);
    }).catch(() => {
      if (!cancelled) setMembers(null);
    });
    return () => {
      cancelled = true;
    };
  }, [teamKey, preview]);
  useEffect(() => {
    if (preview) {
      setTeamProjects([]);
      return undefined;
    }
    if (!teamKey || team?.show_id) {
      setTeamProjects([]);
      return undefined;
    }
    let cancelled = false;
    setTeamProjects([]);
    publicApi.getTeamProjects(teamKey).then(res => {
      if (!cancelled) setTeamProjects(res.data?.items || []);
    }).catch(() => {
      if (!cancelled) setTeamProjects([]);
    });
    return () => {
      cancelled = true;
    };
  }, [teamKey, team?.show_id, preview]);

  // Разделяем модули на системные (sidebar) и контентные (main)
  // Хуки должны быть до любых return
  const {
    sidebarModules,
    contentModules
  } = useMemo(() => selectPageModules(team?.modules, {
    preview,
    excludeContent: isGamesTableModule
  }), [team?.modules, preview]);
  const manualProjectModules = useMemo(() => {
    if (team?.show_id) return [];
    return contentModules.filter(isTeamProjectsModule);
  }, [contentModules, team?.show_id]);
  const firstProjectModuleId = manualProjectModules[0]?.id;
  const projectsVisible = !team?.show_id && (teamProjects.length > 0 || hasManualTeamProjects(manualProjectModules));

  // Текстовые блоки состава, разобранные полностью, заменяются структурированным составом
  const replacedRosterIds = useMemo(() => {
    if (!members?.total) return new Set();
    const blocks = (members.roster_blocks || []).filter(b => b.count > 0);
    // Если хоть один блок разобран не полностью — показываем исходный текст, чтобы не потерять пояснения
    if (blocks.length === 0 || blocks.some(b => !b.complete)) return new Set();
    return new Set(blocks.map(b => b.module_id));
  }, [members]);
  const firstRosterId = contentModules.find(m => replacedRosterIds.has(m.id))?.id;
  const factEntries = useMemo(() => {
    const facts = team?.facts || {};
    if (!facts || typeof facts !== 'object') return [];
    const order = Array.isArray(team?.facts_order) ? team.facts_order : [];
    const seen = new Set();
    const entries = [];
    for (const key of order) {
      if (Object.prototype.hasOwnProperty.call(facts, key)) {
        const value = facts[key];
        if (value !== null && value !== undefined && String(value) !== '') {
          entries.push([key, value]);
          seen.add(key);
        }
      }
    }
    for (const [key, value] of Object.entries(facts)) {
      if (seen.has(key)) continue;
      if (value !== null && value !== undefined && String(value) !== '') {
        entries.push([key, value]);
      }
    }
    return entries;
  }, [team?.facts, team?.facts_order]);
  if (loading) return <PageLoading />;
  if (error || !team) {
    return <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12 text-center">
        <p className="text-gray-500 mb-4">{error || 'Команда не найдена'}</p>
        <Button asChild>
          <Link to={showTeamPath ? '/shows' : '/kvn/teams'}>Вернуться к списку</Link>
        </Button>
      </div>;
  }

  // Хлебные крошки: у команды шоу — шоу и страница «Команды …» (от API), у команды КВН — список команд КВН
  const crumbs = team.show_id ? [{
    title: 'Шоу',
    path: '/shows'
  }, ...(team.breadcrumbs || [])] : [{
    title: 'КВН',
    path: '/kvn'
  }, {
    title: 'Команды КВН',
    path: '/kvn/teams'
  }];
  const showTags = sidebarModules.some(module => module.type === 'tags_cloud') && team.tags?.length > 0;
  const sidebarExtras = <>
    {/* Та же команда в других шоу (related_team_ids) */}
    {team.related_teams?.length > 0 && <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Users className="h-5 w-5" /> {team.show_id ? 'Команда в КВН и других шоу' : 'Команда в других шоу'}
          </CardTitle>
        </CardHeader>
        <CardContent className="p-4 pt-0 space-y-1">
          {team.related_teams.map(rt => <Link key={rt.id} to={rt.url} className="block p-2 rounded hover:bg-gray-100 transition-colors">
              <div className="font-medium text-sm text-blue-700">{rt.name}</div>
              <div className="text-xs text-gray-500">{[teamSubtitle(rt), rt.city].filter(Boolean).join(' · ')}</div>
            </Link>)}
        </CardContent>
      </Card>}

    {/* Team Members */}
    {team.members?.length > 0 && <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Users className="h-5 w-5" /> Состав
          </CardTitle>
        </CardHeader>
        <CardContent className="p-4 pt-0">
          <div className="space-y-3">
            {team.members.map((member, i) => <Link key={i} to={`/people/${member.slug}`} className="flex items-center gap-3 p-2 rounded hover:bg-gray-100 transition-colors">
                <div className="w-10 h-10 bg-gray-100 rounded-full overflow-hidden">
                  {member.photo ? <img src={member.photo} alt={member.name} className="w-full h-full object-cover" /> : <div className="w-full h-full flex items-center justify-center text-gray-400 text-sm font-bold">
                      {member.name?.charAt(0)}
                    </div>}
                </div>
                <div>
                  <div className="font-medium text-sm">{member.name}</div>
                  {member.role && <div className="text-xs text-gray-500">{member.role}</div>}
                </div>
              </Link>)}
          </div>
        </CardContent>
      </Card>}

    {/* Achievements */}
    {team.achievements?.length > 0 && <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Trophy className="h-5 w-5" /> Достижения
          </CardTitle>
        </CardHeader>
        <CardContent className="p-4 pt-0">
          <ul className="space-y-2">
            {team.achievements.map((ach, i) => <li key={i} className="flex items-start gap-2 text-sm">
                <Trophy className="h-4 w-4 text-amber-500 mt-0.5 flex-shrink-0" />
                <span>{ach}</span>
              </li>)}
          </ul>
        </CardContent>
      </Card>}

    {/* Social Links - рендерится если есть модуль social_links */}
    {sidebarModules.find(m => m.type === 'social_links') && team.social_links && Object.keys(team.social_links).length > 0 && <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Share2 className="h-5 w-5" /> Ссылки
          </CardTitle>
        </CardHeader>
        <CardContent className="p-4 pt-0">
          <div className="space-y-2">
            {team.social_links.website && <a href={team.social_links.website} target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 text-blue-600 hover:underline text-sm">
                🌐 Официальный сайт
              </a>}
            {team.social_links.vk && <a href={team.social_links.vk} target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 text-blue-600 hover:underline text-sm">
                VK
              </a>}
            {team.social_links.youtube && <a href={team.social_links.youtube} target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 text-blue-600 hover:underline text-sm">
                YouTube
              </a>}
            {team.social_links.instagram && <a href={team.social_links.instagram} target="_blank" rel="noopener noreferrer" className="flex items-center gap-2 text-blue-600 hover:underline text-sm">
                Instagram
              </a>}
          </div>
        </CardContent>
      </Card>}
  </>;
  return <TeamProfilePage key={teamKey || team.slug} team={team} members={members} modules={contentModules} factEntries={sidebarModules.some(module => module.type === 'facts_table') ? factEntries : []} showPhoto={sidebarModules.some(module => module.type === 'poster_photo')} showTags={showTags} crumbs={crumbs} teamProjects={teamProjects} sidebarExtras={sidebarExtras} ModuleRenderer={ModuleRenderer} />;
}

// Module renderer component (same as PersonDetailPage)
export function ModuleRenderer({
  module,
  rosterMembers
}) {
  if (module.type === 'text_block') {
    const roster = rosterMembers?.roster_blocks?.some(block => block.module_id === module.id);
    const html = module.data?.content || '';
    return <section id={`section-${module.id}`} data-team-section>
      {module.data?.title && <h2>{module.data.title}</h2>}
      <div className={`hp-team-prose${roster ? ' team-roster-text' : ''}`} onErrorCapture={hideBrokenRosterPortrait} dangerouslySetInnerHTML={{
        __html: roster ? rosterHtml(html, rosterMembers, module.id) : html
      }} />
    </section>;
  }
  if (module.type === 'timeline') return <TeamTimeline modules={[{
    id: module.id,
    events: module.data?.events || module.data?.items || []
  }]} />;
  return <CommonModuleRenderer module={module} />;
}
export default function TeamDetailPage(props) {
  return <PublicPreviewProvider enabled={props.preview}><TeamPage {...props} /></PublicPreviewProvider>;
}
