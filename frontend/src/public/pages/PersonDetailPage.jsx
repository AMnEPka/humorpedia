import { PublicPreviewProvider } from '../utils/previewMode';
import { isHtmlPilotEnabled, useHtmlPilotReady, beginPage, isHtmlPilotResultCurrent } from '../utils/htmlPilot';
import { Fragment, useState, useEffect, useMemo } from 'react';
import { useParams, Link, useLocation } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import publicApi from '../utils/api';
import PersonCareer from '../components/competitions/PersonCareer';
import ShowAppearances from '../components/ShowAppearances';
import CommonModuleRenderer from '../components/ModuleRenderer';
import { selectPageModules } from '../components/moduleSelection';
import PageLoading from '../components/PageLoading';
import { usePageTitle } from '@/utils/pageTitle';
import ForeignAgentNotice from '../components/ForeignAgentNotice';
import RelatedArticles from '../components/RelatedArticles';
import RelatedNews from '../components/RelatedNews';
import { personTimelineEvents, personTocItems } from '../design-p4/personTocItems';
import PersonProfilePage, { PersonSection, PersonTimeline } from '../design-p4/PersonProfilePage';
import ProfileAdSlot from '../design-p4/ProfileAdSlot';
// Table of Contents component

const EMPTY_PREVIEW_RELATIONS = [];
const APPEARANCE_LABELS = {
  participant: 'Участник',
  finalist: 'Финалист',
  winner: 'Победитель'
};
const isTextModule = ({
  type
}) => type === 'text' || type === 'text_block';
const isAdSideModule = module => isTextModule(module) && /^(?:команд[аы]\s+КВН|личная жизнь|участие в других проектах)$/i.test(module.data?.title?.trim() || '');
const markAdSideSection = section => {
  if (section) section.setAttribute('data-profile-ad-side', '');
};
function PersonPage({
  preview = false,
  previewDocument = null,
  previewRelations = EMPTY_PREVIEW_RELATIONS
} = {}) {
  const {
    slug
  } = useParams();
  const {
    pathname,
    search,
    key: navigationKey
  } = useLocation();
  const pilot = isHtmlPilotEnabled() && !preview;
  const pilotPathname = pilot ? pathname + search : null;
  const pilotNavigationKey = pilot ? navigationKey : null;
  const [pilotResult, setPilotResult] = useState(null);
  useHtmlPilotReady(pilotResult, {
    preview
  });
  const pilotWaiting = pilot && !isHtmlPilotResultCurrent(pilotResult, pilotPathname, navigationKey);
  const [person, setPerson] = useState(previewDocument);
  const [loading, setLoading] = useState(!preview);
  const [error, setError] = useState('');
  const [career, setCareer] = useState(null);
  const [appearances, setAppearances] = useState([]);
  const [shareMessage, setShareMessage] = useState('');
  usePageTitle(person?.title || (loading ? 'Персона' : error ? 'Персона не найдена' : 'Персона'), {
    enabled: !pilot && !preview
  });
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
        setPilotResult({
          token: pageToken,
          status: 'ready',
          metadata: res.data.page_metadata ?? null
        });
      } catch (err) {
        if (pilot && !active) return;
        setError('Персона не найдена');
        setPilotResult({
          token: pageToken,
          status: err?.response?.status === 404 ? 'not_found' : 'network_error',
          metadata: null
        });
      } finally {
        if (!pilot || active) setLoading(false);
      }
    };
    fetchPerson();
    return () => {
      active = false;
    };
  }, [slug, preview, previewDocument, pilot, pilotPathname, pilotNavigationKey]);
  useEffect(() => {
    if (preview) {
      setCareer({
        teams: [],
        roles: []
      });
      setAppearances((previewRelations || []).filter(item => item.kind === 'appearance').map(item => {
        const showTitle = item.target?.name || item.target?.slug || 'Шоу';
        const showPath = item.target?.path || item.target?.slug;
        const showUrl = showPath ? `/shows/${showPath}` : undefined;
        const achievement = item.achievement || 'participant';
        return {
          id: item.id,
          show_title: showTitle,
          show_path: showPath,
          show_url: showUrl,
          achievement,
          link_url: showUrl,
          caption: `${APPEARANCE_LABELS[achievement] || APPEARANCE_LABELS.participant} проекта «${showTitle}»`
        };
      }));
      return undefined;
    }
    if (!person?._id) return undefined;
    let active = true;
    setCareer(null);
    setAppearances([]);
    publicApi.getPersonCareer(person.slug || person._id).then(({
      data
    }) => {
      if (active) setCareer(data);
    }).catch(() => {
      if (active) setCareer({
        teams: [],
        roles: []
      });
    });
    publicApi.getPersonShows(person._id).then(({
      data
    }) => {
      if (active) setAppearances(data.items || []);
    }).catch(() => {
      if (active) setAppearances([]);
    });
    return () => {
      active = false;
    };
  }, [person?._id, person?.slug, preview, previewRelations]);

  // Разделяем модули на системные (sidebar) и контентные (main)
  // Хуки должны быть до любых return
  const {
    sidebarModules,
    contentModules
  } = useMemo(() => selectPageModules(person?.modules, {
    preview
  }), [person?.modules, preview]);
  const timelineModuleIndex = contentModules.findIndex(module => module.type === 'timeline');
  const careerInsertIndex = timelineModuleIndex === -1 ? contentModules.length : timelineModuleIndex;
  const designToc = useMemo(() => personTocItems(contentModules), [contentModules]);
  if (loading || pilotWaiting) return <PageLoading />;
  if (error || !person) {
    return <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12 text-center">
        <p className="text-gray-500 mb-4">{error || 'Персона не найдена'}</p>
        <Button asChild>
          <Link to="/people">Вернуться к списку</Link>
        </Button>
      </div>;
  }
  const showModule = type => sidebarModules.some(module => module.type === type);
  const hasSocialLinks = showModule('social_links') && Object.keys(person.social_links || {}).length > 0;
  const hasFacts = showModule('facts_table') && Object.keys(person.facts || {}).length > 0;
  const personId = person._id || person.id;
  const contentId = personId || person.slug;
  const leadIndex = contentModules.findIndex(isTextModule);
  const biographyIndex = contentModules.findIndex(module => isTextModule(module) && /^биография$/i.test(module.data?.title?.trim() || ''));
  const familyIndex = contentModules.findIndex(module => isTextModule(module) && /^личная жизнь$/i.test(module.data?.title?.trim() || ''));
  const leadIsUntitled = leadIndex >= 0 && !contentModules[leadIndex].data?.title;
  const getSectionAlias = index => {
    if (index === biographyIndex || biographyIndex === -1 && index === leadIndex && leadIsUntitled) return 'biography';
    if (index === familyIndex) return 'personal-life';
    if (index === timelineModuleIndex) return 'timeline';
    return undefined;
  };
  const firstAdSideIndex = contentModules.findIndex(isAdSideModule);
  const adInsertIndex = Math.min(careerInsertIndex, firstAdSideIndex >= 0 ? firstAdSideIndex : leadIndex >= 0 ? leadIndex + 1 : 0);
  const profileAd = !preview && <ProfileAdSlot />;
  const renderModule = (module, index) => <Fragment key={module.id || index}>
    {index === adInsertIndex && index < careerInsertIndex && profileAd}
    <ModuleRenderer module={module} index={index} personId={personId} alias={getSectionAlias(index)} />
    {!preview && index === 0 && <RelatedNews entityType="person" entityId={contentId} />}
  </Fragment>;
  const emptyArticleNews = !preview && contentModules.length === 0 && <RelatedNews entityType="person" entityId={contentId} />;
  const articleContent = <>
    {contentModules.slice(0, careerInsertIndex).map(renderModule)}
    {adInsertIndex === careerInsertIndex && profileAd}
    <PersonCareer personSlug={person.slug || person._id} career={career} />
    <ShowAppearances personId={personId} appearances={appearances} />
    {contentModules.slice(careerInsertIndex).map((module, index) => renderModule(module, careerInsertIndex + index))}
    <ForeignAgentNotice visible={person.foreign_agent_notice} />
    {!preview && <RelatedArticles contentType="person" contentId={contentId} className={'hp-person-related'} compact={true} />}
  </>;
  const fallbackLead = leadIndex === -1 && (person.seo?.meta_description || person.bio?.occupation?.join(', '));
  return <PersonProfilePage key={person.slug || personId} person={person} showPhoto={showModule('poster_photo')} showFacts={hasFacts} showTags={showModule('tags_cloud')} hasSocialLinks={hasSocialLinks} tocItems={designToc} relationsLoaded={`${career !== null}:${appearances.length}`}>
      {fallbackLead && <PersonSection id="biography" title="Биография" hiddenTitle><p>{fallbackLead}</p></PersonSection>}
      {emptyArticleNews}
      {articleContent}
    </PersonProfilePage>;
}

// Module renderer component
export function ModuleRenderer({
  module,
  index,
  personId,
  alias
}) {
  const normalizeRichText = value => {
    if (typeof value !== 'string') return value || '';
    let v = value;

    // Common SQL/JSON escape artifacts (может быть одинарное/двойное экранирование)
    v = v.replace(/\\+r\\+n/g, '\n').replace(/\\+r/g, '\n').replace(/\\+n/g, '\n');

    // Расэкраниваем кавычки и слеши ("\\\"" и "\\\\\"" и т.п.)
    v = v.replace(/\\+"/g, '"').replace(/\\+'/g, "'");
    v = v.replace(/\\+\//g, '/'); // "\/"/"\\/" -> "/"

    // Иногда попадается "<\/p>" / "<\\/p>" вместо "</p>" и т.п.
    v = v.replace(/<\\+\//g, '</');

    // Иногда лишние слэши перед угловыми скобками
    v = v.replace(/\\+</g, '<').replace(/\\+>/g, '>');
    return v;
  };
  const hasHtmlTags = value => {
    const v = normalizeRichText(value);
    // Detect both real tags and leftovers like <a> or </p>
    return typeof v === 'string' && /<\s*\/?\s*[a-zA-Z][^>]*>/.test(v);
  };
  if (isTextModule(module) || module.type === 'timeline') {
    const {
      title,
      content,
      content_html: contentHtml,
      period
    } = module.data || {};
    const richText = (text, html) => html || hasHtmlTags(text) ? <div className="hp-team-prose" dangerouslySetInnerHTML={{
      __html: html || normalizeRichText(text)
    }} /> : text && <p className="whitespace-pre-line">{normalizeRichText(text)}</p>;
    if (module.type === 'timeline') {
      const events = personTimelineEvents(module, index).map(event => ({
        ...event,
        description: richText(event.description)
      }));
      return <PersonTimeline id={`timeline-${index}`} alias={alias} title={title || 'Хронология'} period={period} events={events}>
        {richText(content, contentHtml)}
      </PersonTimeline>;
    }
    const isBiography = alias === 'biography';
    const id = module.type === 'text_block' ? `section-${index}` : `text-${index}`;
    return <PersonSection id={id} alias={alias} title={title || (isBiography ? 'Биография' : undefined)} hiddenTitle={isBiography}
      sectionRef={isAdSideModule(module) ? markAdSideSection : undefined}>
      {richText(content, contentHtml)}
    </PersonSection>;
  }
  return <CommonModuleRenderer module={module} personId={personId} />;
}
export default function PersonDetailPage(props) {
  return <PublicPreviewProvider enabled={props.preview}><PersonPage {...props} /></PublicPreviewProvider>;
}
