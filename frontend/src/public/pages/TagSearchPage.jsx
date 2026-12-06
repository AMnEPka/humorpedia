import ImportantNewsMark from '../components/ImportantNewsMark';
import { usePublicPageReady } from '../utils/htmlPilot';
import { CatalogPagination, PageBreadcrumbs } from '../design-p4/PageFamily';
import { useState, useEffect } from 'react';
import { useLocation, useParams, useSearchParams, Link } from 'react-router-dom';
import { Loader2, Tag as TagIcon } from 'lucide-react';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import publicApi from '../utils/api';
import { usePageTitle } from '@/utils/pageTitle';
import { contentTypeLabels, getItemPath, getItemTitle } from '../utils/searchResult';
const PAGE_SIZE = 20;
function tagFromPath(pathname, fallback) {
  // React Router turns the literal characters "%2F" in a decoded param into a slash.
  const segment = pathname.replace(/\/$/, '').split('/').pop();
  try {
    return decodeURIComponent(segment);
  } catch {
    return fallback;
  }
}
export default function TagSearchPage() {
  const tag = tagFromPath(useLocation().pathname, useParams().tag);
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number.parseInt(params.get('page'), 10) || 1);
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(true);
  const [metadataError, setMetadataError] = useState(null);
  usePageTitle(tag ? `Тег: ${tag}` : 'Тег');
  usePublicPageReady({ loading, error: metadataError });
  useEffect(() => {
    let active = true;
    setLoading(true);
    setMetadataError(null);
    publicApi.searchByTag(tag, { skip: (page - 1) * PAGE_SIZE, limit: PAGE_SIZE }).then(({ data }) => {
      if (active) setResults(data);
    }).catch(err => {
      if (active) {
        setMetadataError(err);
        setResults(null);
      }
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [tag, page]);
  if (loading) {
    return <div className="flex items-center justify-center min-h-[60vh]">
        <Loader2 className="h-8 w-8 animate-spin text-blue-600" />
      </div>;
  }
  if (!results || results.total === 0) {
    return <div className={'hp-family-page'}>
        {<PageBreadcrumbs current={`Тег: ${tag}`} />}
        <div className="text-center">
          <TagIcon className="h-12 w-12 mx-auto mb-4 text-gray-400" />
          <h1 className="text-2xl font-bold text-gray-900 mb-2">Тег: {tag}</h1>
          {metadataError ? <p className="text-gray-500 mb-4" role="alert">Не удалось загрузить материалы. Обновите страницу.</p> : <p className="text-gray-500 mb-4">Контент с этим тегом не найден</p>}
          <Button asChild>
            <Link to="/">Вернуться на главную</Link>
          </Button>
        </div>
      </div>;
  }
  const groups = Object.entries(results.results);
  const totalPages = Math.max(1, ...groups.map(([, group]) => Math.ceil(group.count / PAGE_SIZE)));
  return <div className={'hp-family-page'}>
      {<PageBreadcrumbs current={`Тег: ${tag}`} />}
      {/* Header */}
      <div className="mb-8">
        <div className="flex items-center gap-3 mb-2">
          <TagIcon className="h-8 w-8 text-blue-600" />
          <h1 className="text-3xl font-bold text-gray-900">{tag}</h1>
        </div>
        <p className="text-gray-600">
          Найдено материалов: <strong>{results.total}</strong>
        </p>
      </div>

      {/* Results by type */}
      <div className="space-y-6">
        {groups.filter(([, group]) => group.items.length).map(([type, data]) => <Card key={type}>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                {contentTypeLabels[type] || type}
                <Badge variant="secondary">{data.count}</Badge>
              </CardTitle>
            </CardHeader>
            <CardContent>
              <div className="grid md:grid-cols-2 gap-4">
                {data.items.map(item => <Link key={item._id} to={getItemPath(item, type)} className="block p-4 rounded-lg border hover:bg-gray-50 transition-colors">
                    <h3 className="font-medium text-gray-900 mb-2">
                      {getItemTitle(item, type)}<ImportantNewsMark important={type === 'news' && item.important} />
                    </h3>
                    {item.excerpt && <p className="text-sm text-gray-600 line-clamp-2">
                        {item.excerpt}
                      </p>}
                    {item.description && <p className="text-sm text-gray-600 line-clamp-2">
                        {item.description}
                      </p>}
                    {item.tags && item.tags.length > 1 && <div className="flex flex-wrap gap-1 mt-2">
                        {item.tags.filter(t => t !== tag).slice(0, 3).map(t => <Badge key={t} variant="outline" className="text-xs">
                            {t}
                          </Badge>)}
                      </div>}
                  </Link>)}
              </div>
            </CardContent>
          </Card>)}
      </div>
      <CatalogPagination page={page} totalPages={totalPages} onPage={nextPage => {
        const next = new URLSearchParams(params);
        if (nextPage === 1) next.delete('page');
        else next.set('page', String(nextPage));
        setParams(next);
      }} />
    </div>;
}
