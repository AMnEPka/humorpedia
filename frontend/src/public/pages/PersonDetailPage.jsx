import { isHtmlPilotEnabled, useHtmlPilotReady, beginPage, isHtmlPilotResultCurrent } from '../utils/htmlPilot';
import { Fragment, useState, useEffect, useMemo } from 'react';
import { useParams, Link, useLocation } from 'react-router-dom';
import { Share2, List } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import publicApi from '../utils/api';
import PersonCareer from '../components/competitions/PersonCareer';
import ShowAppearances from '../components/ShowAppearances';
import CommonModuleRenderer from '../components/ModuleRenderer';
import { selectPageModules } from '../components/moduleSelection';
import TextModuleCard from '../components/TextModuleCard';
import PageLoading from '../components/PageLoading';
import { scrollToModule } from '../components/moduleNavigation';
import { usePageTitle } from '@/utils/pageTitle';
import ForeignAgentNotice, { ForeignAgentMarker } from '../components/ForeignAgentNotice';
import { personPhotoUrl } from '@/utils/media';
import FittedImage from '@/components/FittedImage';
import RelatedArticles from '../components/RelatedArticles';
import RatingCard from '../components/RatingCard';
import RelatedNews from '../components/RelatedNews';
import { sharePage } from '../utils/share';
import { useDesignPilot } from '../design-p4/DesignPilot';
import { personTimelineEvents, personTocItems } from '../design-p4/personTocItems';
import PersonProfilePage, { PersonSection, PersonTimeline } from '../design-p4/PersonProfilePage';
import PersonSocialLinks from '../components/PersonSocialLinks';
import PersonFacts from '../design-p4/PersonFacts';

// Table of Contents component
function TableOfContents({ modules, mode = 'auto', contentType = 'person' }) {
  const items = useMemo(() => {
    if (!modules || modules.length === 0) return [];
    
    // For person pages, extract events from timeline modules
    if (contentType === 'person') {
      const timelineItems = [];
      modules.forEach((m, moduleIdx) => {
        if (m.type === 'timeline' && m.data?.events) {
          m.data.events.forEach((event, eventIdx) => {
            timelineItems.push({
              id: `timeline-${moduleIdx}-event-${eventIdx}`,
              label: event.year || event.date || `Событие ${eventIdx + 1}`,
              title: event.title || 'Без названия'
            });
          });
        }
      });
      return timelineItems;
    }
    
    // For other content, extract from text_block modules with titles
    return modules
      .filter(m => m.type === 'text_block' && m.data?.title)
      .map((m, idx) => ({
        id: `section-${idx}`,
        label: m.data.title,
        title: m.data.title
      }));
  }, [modules, contentType]);

  if (items.length === 0) return null;

  return (
    <Card className="mt-6 hp-p4-legacy-toc">
      <CardHeader className="pb-2">
        <CardTitle className="text-lg flex items-center gap-2">
          <List className="h-5 w-5" /> Оглавление
        </CardTitle>
      </CardHeader>
      <CardContent className="p-4 pt-0">
        <nav className="space-y-1">
          {items.map((item, i) => (
            <button
              key={i}
              onClick={(event) => scrollToModule(event, item.id)}
              className="w-full text-left px-2 py-1.5 text-sm rounded hover:bg-gray-100 transition-colors flex items-start gap-2"
            >
              <span className="text-blue-600 font-medium whitespace-nowrap">{item.label}</span>
              {item.title !== item.label && (
                <span className="text-gray-600 truncate">{item.title}</span>
              )}
            </button>
          ))}
        </nav>
      </CardContent>
    </Card>
  );
}

const EMPTY_PREVIEW_RELATIONS = [];
const APPEARANCE_LABELS = { participant: 'Участник', finalist: 'Финалист', winner: 'Победитель' };
const isTextModule = ({ type }) => type === 'text' || type === 'text_block';

export default function PersonDetailPage({ preview = false, previewDocument = null, previewRelations = EMPTY_PREVIEW_RELATIONS } = {}) {
  const { enabled: publicPilot } = useDesignPilot();
  const designPilot = publicPilot && !preview;
  const { slug } = useParams();
  const { pathname, search, key: navigationKey } = useLocation();
  const pilot = isHtmlPilotEnabled() && !preview;
  const pilotPathname = pilot ? pathname + search : null;
  const pilotNavigationKey = pilot ? navigationKey : null;
  const [pilotResult, setPilotResult] = useState(null);
  useHtmlPilotReady(pilotResult, { preview });
  const pilotWaiting = pilot && !isHtmlPilotResultCurrent(pilotResult, pilotPathname, navigationKey);
  const [person, setPerson] = useState(previewDocument);
  const [loading, setLoading] = useState(!preview);
  const [error, setError] = useState('');
  const [career, setCareer] = useState(null);
  const [appearances, setAppearances] = useState([]);
  const [shareMessage, setShareMessage] = useState('');

  usePageTitle(person?.title || (loading ? 'Человек' : (error ? 'Человек не найден' : 'Человек')), { enabled: !pilot });

  useEffect(() => {
    if (preview) {
      setPerson(previewDocument);
      setLoading(false);
      setError('');
      return undefined;
    }
    let active = true;
    const pageToken = pilot ? beginPage(pilotPathname, pilotNavigationKey) : null;
    const fetchPerson = async () => {
      setLoading(true);
      setError('');
      setShareMessage('');
      try {
        const res = await publicApi.getPerson(slug);
        if (pilot && !active) return;
        setPerson(res.data);
        setPilotResult({ token: pageToken, status: 'ready', metadata: res.data.page_metadata ?? null });
      } catch (err) {
        if (pilot && !active) return;
        setError('Человек не найден');
        setPilotResult({ token: pageToken, status: err?.response?.status === 404 ? 'not_found' : 'network_error', metadata: null });
      } finally {
        if (!pilot || active) setLoading(false);
      }
    };
    fetchPerson();
    return () => { active = false; };
  }, [slug, preview, previewDocument, pilot, pilotPathname, pilotNavigationKey]);

  useEffect(() => {
    if (preview) {
      setCareer({ teams: [], roles: [] });
      setAppearances((previewRelations || []).filter((item) => item.kind === 'appearance').map((item) => {
        const showTitle = item.target?.name || item.target?.slug || 'Шоу';
        const showPath = item.target?.path || item.target?.slug;
        const showUrl = showPath ? `/shows/${showPath}` : undefined;
        const achievement = item.achievement || 'participant';
        return {
          id: item.id,
          show_title: showTitle,
          show_path: showPath,
          show_url: showUrl,
          link_url: showUrl,
          caption: `${APPEARANCE_LABELS[achievement] || APPEARANCE_LABELS.participant} проекта «${showTitle}»`,
        };
      }));
      return undefined;
    }
    if (!person?._id) return undefined;
    let active = true;
    setCareer(null);
    setAppearances([]);
    publicApi.getPersonCareer(person.slug || person._id)
      .then(({ data }) => { if (active) setCareer(data); })
      .catch(() => { if (active) setCareer({ teams: [], roles: [] }); });
    publicApi.getPersonShows(person._id)
      .then(({ data }) => { if (active) setAppearances(data.items || []); })
      .catch(() => { if (active) setAppearances([]); });
    return () => { active = false; };
  }, [person?._id, person?.slug, preview, previewRelations]);

  // Разделяем модули на системные (sidebar) и контентные (main)
  // Хуки должны быть до любых return
  const { sidebarModules, contentModules } = useMemo(() => (
    selectPageModules(person?.modules, { preview })
  ), [person?.modules, preview]);

  const timelineModuleIndex = contentModules.findIndex(module => module.type === 'timeline');
  const careerInsertIndex = timelineModuleIndex === -1 ? contentModules.length : timelineModuleIndex;
  const designToc = useMemo(() => designPilot ? personTocItems(contentModules) : [], [contentModules, designPilot]);

  if (loading || pilotWaiting) return <PageLoading />;

  if (error || !person) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12 text-center">
        <p className="text-gray-500 mb-4">{error || 'Человек не найден'}</p>
        <Button asChild>
          <Link to="/people">Вернуться к списку</Link>
        </Button>
      </div>
    );
  }

  const showModule = type => sidebarModules.some(module => module.type === type);
  const hasSocialLinks = showModule('social_links') && Object.keys(person.social_links || {}).length > 0;
  const hasFacts = showModule('facts_table') && Object.keys(person.facts || {}).length > 0;
  const personId = person._id || person.id;
  const contentId = personId || person.slug;
  const leadIndex = designPilot ? contentModules.findIndex(isTextModule) : -1;
  const biographyIndex = designPilot ? contentModules.findIndex(module => isTextModule(module) && /^биография$/i.test(module.data?.title?.trim() || '')) : -1;
  const familyIndex = designPilot ? contentModules.findIndex(module => isTextModule(module) && /^личная жизнь$/i.test(module.data?.title?.trim() || '')) : -1;
  const leadIsUntitled = leadIndex >= 0 && !contentModules[leadIndex].data?.title;
  const getSectionAlias = index => {
    if (index === biographyIndex || (biographyIndex === -1 && index === leadIndex && leadIsUntitled)) return 'biography';
    if (index === familyIndex) return 'personal-life';
    if (index === timelineModuleIndex) return 'timeline';
    return undefined;
  };
  const renderModule = (module, index) => <Fragment key={module.id || index}>
    <ModuleRenderer module={module} index={index} personId={personId} profile={designPilot}
      alias={designPilot ? getSectionAlias(index) : undefined} />
    {!preview && index === 0 && <RelatedNews entityType="person" entityId={contentId} />}
  </Fragment>;
  const emptyArticleNews = !preview && contentModules.length === 0 && <RelatedNews entityType="person" entityId={contentId} />;
  const articleContent = <>
    {contentModules.slice(0, careerInsertIndex).map(renderModule)}
    <PersonCareer personSlug={person.slug || person._id} career={career} />
    <ShowAppearances personId={personId} appearances={appearances} />
    {contentModules.slice(careerInsertIndex).map((module, index) => renderModule(module, careerInsertIndex + index))}
    <ForeignAgentNotice visible={person.foreign_agent_notice} />
    {!preview && <RelatedArticles contentType="person" contentId={contentId}
      className={designPilot ? 'hp-person-related' : undefined} compact={designPilot} />}
  </>;

  if (designPilot) {
    const fallbackLead = leadIndex === -1 && (person.seo?.meta_description || person.bio?.occupation?.join(', '));
    return <PersonProfilePage key={person.slug || personId} person={person} showPhoto={showModule('poster_photo')}
      showFacts={hasFacts} showTags={showModule('tags_cloud')} hasSocialLinks={hasSocialLinks} tocItems={designToc}
      relationsLoaded={`${career !== null}:${appearances.length}`}>
      {fallbackLead && <PersonSection id="biography" title="Биография" hiddenTitle><p>{fallbackLead}</p></PersonSection>}
      {emptyArticleNews}
      {articleContent}
    </PersonProfilePage>;
  }

  const personTags = <>
          {sidebarModules.find(m => m.type === 'tags_cloud') && person.tags?.length > 0 && (
            <div role="group" aria-label="Теги" className="flex flex-wrap gap-2 hp-p4-person-tags">
              {person.tags.map((tag, i) => (
                <Link key={i} to={`/tags/${encodeURIComponent(tag)}`}>
                  <Badge variant="secondary" className="text-sm px-3 py-1 cursor-pointer hover:bg-blue-100">
                    {tag}
                  </Badge>
                </Link>
              ))}
            </div>
          )}
  </>;

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      {/* Breadcrumb */}
      <nav className="mb-6" aria-label="Путь к странице">
        <ol className="flex items-center gap-2 text-sm text-gray-500">
          <li><Link to="/" className="hover:text-blue-600">Главная</Link></li>
          <li>/</li>
          <li><Link to="/people" className="hover:text-blue-600">Люди</Link></li>
          <li>/</li>
          <li className="text-gray-900 truncate max-w-[200px]">{person.title}</li>
        </ol>
      </nav>

      <div className="grid lg:grid-cols-3 gap-8 hp-p4-person-grid">
        {/* Sidebar - динамический рендер системных модулей */}
        <div className="lg:col-span-1 space-y-6 min-w-0 hp-p4-person-side">
          {/* Заголовок под фото */}
          <Card className="hp-p4-person-profile">
            <CardContent className="p-6 flex flex-col">
              {/* Poster Photo Module */}
              {showModule('poster_photo') && (
                <FittedImage
                  src={personPhotoUrl(person)}
                  fallbackKey={person}
                  alt=""
                  className="aspect-square rounded-lg mb-4 order-3 lg:order-1"
                  loading="eager"
                />
              )}
              
              {/* Name */}
              <h1 className="text-2xl font-bold text-gray-900 mb-3 order-1 lg:order-2">
                {person.title}{person.foreign_agent && <ForeignAgentMarker />}
              </h1>

              <div className="lg:hidden mb-4 rounded-lg bg-blue-50 p-4 order-2 lg:order-3 hp-p4-person-intro" aria-label="Кратко о человеке">
                <p className="text-sm text-gray-800">
                  {person.seo?.meta_description || person.bio?.occupation?.join(', ') || 'Биография и проекты — ниже на странице.'}
                </p>
                {(career?.teams?.length > 0 || appearances.length > 0) && (
                  <div className="flex flex-wrap gap-2 mt-3">
                    {(career?.teams || []).filter(({ team }) => !team?.show_id).slice(0, 2).map(({ team }) => (
                      <Link key={team.id} to={team.url || `/kvn/teams/${team.slug}`}
                        className="inline-flex min-h-11 items-center rounded bg-white px-3 text-sm text-blue-700 underline">
                        {team.name}
                      </Link>
                    ))}
                    {appearances.slice(0, 2).map(item => (
                      <Link key={item.id} to={item.link_url || item.show_url}
                        className="inline-flex min-h-11 items-center rounded bg-white px-3 text-sm text-blue-700 underline">
                        {item.link_url && item.link_url !== item.show_url ? item.caption : (item.show_title || item.caption)}
                      </Link>
                    ))}
                  </div>
                )}
              </div>
              
              {/* Social links */}
              {hasSocialLinks && <PersonSocialLinks links={person.social_links} />}

              {/* Share */}
              {!preview && <Button variant="outline" className="w-full mb-4 order-5" onClick={async () => {
                try { setShareMessage(await sharePage(person.title) ? 'Ссылка скопирована' : ''); }
                catch { setShareMessage('Не удалось скопировать ссылку'); }
              }}>
                <Share2 className="mr-2 h-4 w-4" /> Поделиться
              </Button>}
              {!preview && <span role="status" className="block text-sm text-gray-600 order-5">{shareMessage}</span>}

              {/* Facts Table Module */}
              {hasFacts && <PersonFacts person={person} />}
            </CardContent>
          </Card>

          {!preview && <RatingCard entityType="person" entityId={personId} className="hp-p4-rating" />}

          {/* Table of Contents */}
          <TableOfContents modules={contentModules} contentType="person" />
        </div>

        {/* Main content - динамический рендер контентных модулей */}
        <div className="lg:col-span-2 space-y-6 min-w-0 hp-p4-person-main">
          {emptyArticleNews}
          {personTags}
          {articleContent}
        </div>
      </div>
    </div>
  );
}

// Module renderer component
export function ModuleRenderer({ module, index, personId, profile = false, alias }) {
  const normalizeRichText = (value) => {
    if (typeof value !== 'string') return value || '';
    let v = value;

    // Common SQL/JSON escape artifacts (может быть одинарное/двойное экранирование)
    v = v
      .replace(/\\+r\\+n/g, '\n')
      .replace(/\\+r/g, '\n')
      .replace(/\\+n/g, '\n');

    // Расэкраниваем кавычки и слеши ("\\\"" и "\\\\\"" и т.п.)
    v = v.replace(/\\+"/g, '"').replace(/\\+'/g, "'");
    v = v.replace(/\\+\//g, '/'); // "\/"/"\\/" -> "/"

    // Иногда попадается "<\/p>" / "<\\/p>" вместо "</p>" и т.п.
    v = v.replace(/<\\+\//g, '</');

    // Иногда лишние слэши перед угловыми скобками
    v = v.replace(/\\+</g, '<').replace(/\\+>/g, '>');

    return v;
  };

  const hasHtmlTags = (value) => {
    const v = normalizeRichText(value);
    // Detect both real tags and leftovers like <a> or </p>
    return typeof v === 'string' && /<\s*\/?\s*[a-zA-Z][^>]*>/.test(v);
  };

  if (profile && (isTextModule(module) || module.type === 'timeline')) {
    const { title, content, content_html: contentHtml, period } = module.data || {};
    const richText = (text, html) => html || hasHtmlTags(text)
      ? <div className="hp-team-prose" dangerouslySetInnerHTML={{ __html: html || normalizeRichText(text) }} />
      : text && <p className="whitespace-pre-line">{normalizeRichText(text)}</p>;
    if (module.type === 'timeline') {
      const events = personTimelineEvents(module, index).map(event => ({ ...event, description: richText(event.description) }));
      return <PersonTimeline id={`timeline-${index}`} alias={alias} title={title || 'Хронология'} period={period} events={events}>
        {richText(content, contentHtml)}
      </PersonTimeline>;
    }
    const isBiography = alias === 'biography';
    const id = module.type === 'text_block' ? `section-${index}` : `text-${index}`;
    return <PersonSection id={id} alias={alias} title={title || (isBiography ? 'Биография' : undefined)} hiddenTitle={isBiography}>
      {richText(content, contentHtml)}
    </PersonSection>;
  }

  switch (module.type) {
    case 'timeline':
      return (
        <Card id={`timeline-${index}`} className="scroll-mt-4">
          <CardHeader className="pb-3">
            <div className="flex items-start justify-between gap-4">
              <div className="flex-1">
                {module.data?.period && (
                  <div className="text-sm font-medium text-blue-600 mb-1">
                    {module.data.period}
                  </div>
                )}
                <CardTitle className="text-xl">{module.data?.title || 'Хронология'}</CardTitle>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            {/* Render events array if present */}
            {module.data?.events && module.data.events.length > 0 ? (
              <div className="space-y-4">
                {module.data.events.map((event, i) => (
                  <div 
                    key={i} 
                    id={`timeline-${index}-event-${i}`}
                    className="flex gap-4 scroll-mt-4"
                  >
                    <div className="flex flex-col items-center">
                      <div className="w-3 h-3 rounded-full bg-blue-500 flex-shrink-0" />
                      {i < module.data.events.length - 1 && (
                        <div className="w-0.5 flex-1 bg-gray-200 mt-1" />
                      )}
                    </div>
                    <div className="flex-1 pb-4">
                      <div className="text-sm font-medium text-blue-600">
                        {event.date || event.year}
                      </div>
                      <div className="font-medium">{event.title}</div>
                      {event.description && (
                        hasHtmlTags(event.description) ? (
                          <div
                            className="prose prose-sm max-w-none text-gray-600 mt-1"
                            dangerouslySetInnerHTML={{ __html: normalizeRichText(event.description) }}
                          />
                        ) : (
                          <p className="text-gray-600 text-sm mt-1 whitespace-pre-line">{normalizeRichText(event.description)}</p>
                        )
                      )}
                    </div>
                  </div>
                ))}
              </div>
            ) : module.data?.content_html ? (
              <div 
                className="prose prose-sm max-w-none text-gray-700"
                dangerouslySetInnerHTML={{ __html: module.data.content_html }}
              />
            ) : module.data?.content ? (
              hasHtmlTags(module.data.content) ? (
                <div
                  className="prose prose-sm max-w-none text-gray-700"
                  dangerouslySetInnerHTML={{ __html: normalizeRichText(module.data.content) }}
                />
              ) : (
                <p className="text-gray-700 leading-relaxed whitespace-pre-line">
                  {normalizeRichText(module.data.content)}
                </p>
              )
            ) : null}
          </CardContent>
        </Card>
      );
    
    case 'text':
      return (
        <Card id={`text-${index}`}>
          <CardContent className="p-6">
            {module.data?.content_html ? (
              <div 
                className="prose prose-sm max-w-none text-gray-700"
                dangerouslySetInnerHTML={{ __html: module.data.content_html }}
              />
            ) : hasHtmlTags(module.data?.content) ? (
              <div
                className="prose prose-sm max-w-none text-gray-700"
                dangerouslySetInnerHTML={{ __html: normalizeRichText(module.data.content) }}
              />
            ) : (
              <p className="text-gray-700 leading-relaxed whitespace-pre-line">
                {normalizeRichText(module.data?.content)}
              </p>
            )}
          </CardContent>
        </Card>
      );
    
    case 'text_block':
      return <TextModuleCard id={'section-' + index} title={module.data?.title}
        content={normalizeRichText(module.data?.content || '')} />;

    default:
      return <CommonModuleRenderer module={module} personId={personId} />;
  }
}
