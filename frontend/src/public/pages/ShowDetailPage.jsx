import { PublicPreviewProvider } from '../utils/previewMode';
import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect, useMemo } from 'react';
import { useParams, Link } from 'react-router-dom';
import { publicApi } from '../utils/api';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { usePageTitle } from '@/utils/pageTitle';
import { contentImageUrl } from '@/utils/media';
import FittedImage from '@/components/FittedImage';
import ContentTable from '../components/ContentTable';
import CommonModuleRenderer from '../components/ModuleRenderer';
import { selectPageModules } from '../components/moduleSelection';
import TextModuleCard from '../components/TextModuleCard';
import PageLoading from '../components/PageLoading';
import CollapsibleCard from '../components/CollapsibleCard';
import TeamDetailPage from './TeamDetailPage';
import { isShowTeamPath } from '@/utils/teams';
import ShowProfilePage from '../design-p4/ShowProfilePage';
import ShowSeasonPage from '../design-p4/ShowSeasonPage';
import { hasShowSeasonRounds } from '../design-p4/showSeasonContent';

// Module renderer component
export function ModuleRenderer({
  module
}) {
  if (!module || module.visible === false) return null;

  // Add table styles
  const tableStyles = `
    table {
      border-collapse: collapse;
      width: 100%;
      margin: 1rem 0;
      border: 1px solid #e5e7eb;
    }
    th, td {
      border: 1px solid #e5e7eb;
      padding: 0.5rem 0.75rem;
      text-align: left;
    }
    th {
      background-color: #f3f4f6;
      font-weight: 600;
    }
    tr:nth-child(even) {
      background-color: #f9fafb;
    }
  `;
  switch (module.type) {
    case 'text_block':
      if (module.data?.collapsed) {
        return <CollapsibleCard title={module.data.title}>
            <style>{tableStyles}</style>
            <div className="prose prose-sm max-w-none overflow-x-auto break-words" dangerouslySetInnerHTML={{
            __html: module.data?.content || ''
          }} />
          </CollapsibleCard>;
      }
      return <TextModuleCard title={module.data?.title} styles={tableStyles} bodyClassName="prose prose-lg max-w-none overflow-x-auto break-words" content={module.data?.content || ''} />;
    case 'gallery':
    case 'video':
      return <CommonModuleRenderer module={module} />;
    case 'cast_list':
      return <div>
          <h3 className="text-lg font-bold mb-3">{module.data?.title || 'Участники'}</h3>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            {module.data?.cast?.map((person, i) => <Link key={i} to={`/people/${person.slug || person.id}`} className="text-center group">
                <div className="aspect-square rounded-full overflow-hidden bg-muted mb-2 mx-auto w-20 h-20">
                  <FittedImage src={contentImageUrl(person, person.photo)} fallbackKey={person.slug || person.name} alt={person.name} className="w-full h-full" fit="cover" />
                </div>
                <div className="font-medium text-sm group-hover:text-primary transition-colors">
                  {person.name}
                </div>
                {person.role && <div className="text-xs text-muted-foreground">{person.role}</div>}
              </Link>)}
          </div>
        </div>;
    case 'table':
      if (!module.data?.rows?.length) return null;
      if (module.data.collapsed) {
        return <CollapsibleCard title={module.data.title}>
            <ContentTable data={module.data} />
          </CollapsibleCard>;
      }
      return <Card>
          {module.data.title && <CardHeader><CardTitle>{module.data.title}</CardTitle></CardHeader>}
          <CardContent><ContentTable data={module.data} /></CardContent>
        </Card>;
    case 'timeline':
      if (!module.data?.events?.length) return null;
      return <Card>
          <CardHeader><CardTitle>{module.data.title || 'Хронология'}</CardTitle></CardHeader>
          <CardContent className="space-y-4">
            {module.data.events.map((event, i) => <div key={i} className="border-l-2 border-blue-500 pl-4">
                <div className="text-sm font-medium text-blue-600">{event.date || event.year}</div>
                <div className="font-medium">{event.title}</div>
                {event.description && <div className="prose prose-sm max-w-none text-gray-600 mt-1" dangerouslySetInnerHTML={{
              __html: event.description
            }} />}
              </div>)}
          </CardContent>
        </Card>;
    case 'participants':
      if (!module.data?.items?.length) return null;
      return <Card>
          <CardHeader><CardTitle>{module.data.title || 'Участники'}</CardTitle></CardHeader>
          <CardContent>
            <div className="grid sm:grid-cols-2 gap-4">
              {module.data.items.map((item, i) => {
              const photo = contentImageUrl(item.person_slug || item.name, item.photo);
              const card = <>
                    <div className="w-20 h-24 flex-shrink-0 rounded-md overflow-hidden bg-muted">
                      <FittedImage src={photo} fallbackKey={item.person_slug || item.name} alt={item.name} className="w-full h-full" imageClassName="object-top" fit="cover" />
                    </div>
                    <div className="min-w-0 text-sm">
                      <div className="font-semibold text-base mb-1">{item.name}</div>
                      {(item.facts || []).map((fact, j) => <div key={j} className="text-gray-600">
                          <span className="text-gray-500">{fact.title}:</span> {fact.value}
                        </div>)}
                    </div>
                  </>;
              return item.person_url ? <Link key={i} to={item.person_url} className="flex gap-3 p-3 rounded-lg border bg-white min-w-0 hover:border-blue-400 hover:bg-blue-50/30 transition-colors">
                    {card}
                  </Link> : <div key={i} className="flex gap-3 p-3 rounded-lg border bg-white min-w-0">{card}</div>;
            })}
            </div>
          </CardContent>
        </Card>;
    case 'seasons_list':
      return <div>
          <h3 className="text-lg font-bold mb-3">{module.data?.title || 'Сезоны'}</h3>
          <div className="space-y-2">
            {module.data?.seasons?.map((season, i) => <Card key={i}>
                <CardContent className="p-4">
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="font-medium">{season.title || `Сезон ${i + 1}`}</div>
                      {season.year && <div className="text-sm text-muted-foreground">{season.year}</div>}
                    </div>
                    {season.episodes_count && <Badge variant="secondary">{season.episodes_count} серий</Badge>}
                  </div>
                </CardContent>
              </Card>)}
          </div>
        </div>;
    default:
      return <CommonModuleRenderer module={module} />;
  }
}
function ShowDetailPageContent({
  preview = false,
  previewDocument = null,
  previewRelations = []
} = {}) {
  const {
    slug,
    parentSlug,
    childSlug,
    grandchildSlug,
    greatGrandchildSlug
  } = useParams();
  // Собираем полный путь из всех параметров
  // Если есть parentSlug, значит это вложенный путь
  const fullPath = parentSlug ? [parentSlug, childSlug, grandchildSlug, greatGrandchildSlug].filter(Boolean).join('/') : slug;

  // /shows/{шоу}/teams/{slug} — страница команды шоу
  if (isShowTeamPath(fullPath)) {
    return <TeamDetailPage showTeamPath={fullPath} preview={preview} previewDocument={previewDocument} previewRelations={previewRelations} />;
  }
  return <ShowPage key={preview ? 'preview' : fullPath} fullPath={fullPath} preview={preview} previewDocument={previewDocument} previewRelations={previewRelations} />;
}
function ShowPage({
  fullPath,
  preview = false,
  previewDocument = null,
  previewRelations = []
}) {
  const [show, setShow] = useState(previewDocument);
  const [loading, setLoading] = useState(!preview);
  const [error, setError] = useState(null);
  usePageTitle(show?.title || (loading ? 'Шоу' : error ? 'Шоу не найдено' : 'Шоу'), {
    enabled: !preview
  });
  usePublicPageReady({
    loading,
    error,
    enabled: !preview
  });
  useEffect(() => {
    if (preview) {
      setShow(previewDocument);
      setLoading(false);
      setError(null);
      return undefined;
    }
    if (!fullPath) {
      setError('Шоу не найдено');
      setLoading(false);
      return;
    }

    // by-path отдаёт и корневые, и вложенные шоу вместе с дочерними страницами и хлебными крошками
    let active = true;
    setLoading(true);
    setError(null);
    publicApi.getShowByPath(fullPath).then(res => {
      if (active) setShow(res.data);
    }).catch(() => {
      if (active) setError('Шоу не найдено');
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => {
      active = false;
    };
  }, [fullPath, preview, previewDocument]);

  // Разделяем модули на системные (sidebar) и контентные (main)
  // Хуки должны быть до любых return
  const {
    sidebarModules,
    contentModules
  } = useMemo(() => selectPageModules(show?.modules, {
    preview
  }), [show?.modules, preview]);
  if (loading) return <PageLoading height="min-h-[400px]" color="text-primary" />;
  if (error || !show) {
    return <div className="container max-w-4xl mx-auto py-12 px-4 text-center">
        <h1 className="text-2xl font-bold mb-4">Шоу не найдено</h1>
        <Button asChild>
          <Link to="/shows">← К списку шоу</Link>
        </Button>
      </div>;
  }
  // Строим breadcrumb из full_path
  const buildBreadcrumbs = () => {
    const crumbs = [{
      label: 'Главная',
      path: '/'
    }, {
      label: 'Шоу',
      path: '/shows'
    }];
    (show.breadcrumbs || []).forEach(crumb => crumbs.push({
      label: crumb.title,
      path: crumb.path
    }));

    // Текущая страница (без ссылки)
    crumbs.push({
      label: show.title,
      path: null
    });
    return crumbs;
  };
  const breadcrumbs = buildBreadcrumbs();
  const pagePath = preview ? show.full_path || show.slug : fullPath;
  if (hasShowSeasonRounds(pagePath, contentModules)) return <ShowSeasonPage key={pagePath} show={show} path={pagePath} breadcrumbs={breadcrumbs} sidebarModules={sidebarModules} contentModules={contentModules} ModuleRenderer={ModuleRenderer} />;
  return <ShowProfilePage key={pagePath} show={show} breadcrumbs={breadcrumbs} sidebarModules={sidebarModules} contentModules={contentModules} ModuleRenderer={ModuleRenderer} />;
}
export default function ShowDetailPage(props) {
  return <PublicPreviewProvider enabled={props.preview}><ShowDetailPageContent {...props} /></PublicPreviewProvider>;
}
