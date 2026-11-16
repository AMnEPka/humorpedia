import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Loader2, ChevronLeft, ChevronRight } from 'lucide-react';
import { Button } from '@/components/ui/button';
import publicApi from '../utils/api';
import ArticleCard from '../components/ArticleCard';
import { contentImageUrl } from '@/utils/media';
import { useDesignPilot } from '../design-p4/DesignPilot';
import { CatalogCoverCard, CatalogPagination, PageBreadcrumbs } from '../design-p4/PageFamily';

export default function ArticlesListPage() {
  const { enabled: designPilot } = useDesignPilot();
  const [searchParams, setSearchParams] = useSearchParams();
  const [articles, setArticles] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [metadataError, setMetadataError] = useState(null);
  
  const page = Math.max(1, Number.parseInt(searchParams.get('page'), 10) || 1);
  const limit = 12;

  usePublicPageReady({loading, error: metadataError});

  useEffect(() => {
    const fetchArticles = async () => {
      setLoading(true);
    setMetadataError(null);
      try {
        const res = await publicApi.getArticles({ 
          skip: (page - 1) * limit,
          limit,
          sort: '-published_at' 
        });
        setArticles(res.data.items || []);
        setTotal(res.data.total || 0);
      } catch (err) {
        setMetadataError(err);
        console.error('Error fetching articles:', err);
      } finally {
        setLoading(false);
      }
    };
    fetchArticles();
  }, [page]);

  const totalPages = Math.ceil(total / limit);
  const onPage = nextPage => {
    const params = new URLSearchParams(searchParams);
    params.set('page', String(nextPage));
    setSearchParams(params);
  };

  if (designPilot) return <div className="hp-family-page">
    <PageBreadcrumbs current="Статьи" />
    <h1 className="hp-family-heading">Статьи</h1>
    {loading ? <p className="hp-family-note" role="status">Загружаем статьи…</p>
      : metadataError ? <p className="hp-family-note" role="alert">Не удалось загрузить статьи. Обновите страницу.</p>
        : !articles.length ? <p className="hp-family-note">Нет статей</p>
          : <>
            <ul className="hp-family-grid">
              {articles.map(article => <CatalogCoverCard key={article._id || article.id || article.slug}
                title={article.title} to={`/articles/${article.slug}`} item={article}
                image={contentImageUrl(article, article.image, article.cover_image, article.poster)}>
                {article.excerpt && <p>{article.excerpt}</p>}
                {article.published_at && <p><time dateTime={article.published_at}>
                  {new Date(article.published_at).toLocaleDateString('ru-RU', { timeZone: 'Europe/Moscow' })}
                </time></p>}
                {typeof article.rating === 'number' && article.rating > 0 && <p>Оценка: {article.rating.toFixed(1)}</p>}
              </CatalogCoverCard>)}
            </ul>
            <CatalogPagination page={page} totalPages={totalPages} onPage={onPage} />
          </>}
  </div>;

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      {/* Breadcrumb */}
      <nav className="mb-6">
        <ol className="flex items-center gap-2 text-sm text-gray-500">
          <li><Link to="/" className="hover:text-blue-600">Главная</Link></li>
          <li>/</li>
          <li className="text-gray-900">Статьи</li>
        </ol>
      </nav>

      <h1 className="text-3xl font-bold text-gray-900 mb-8">Статьи</h1>

      {loading ? (
        <div className="flex items-center justify-center min-h-[40vh]">
          <Loader2 className="h-8 w-8 animate-spin text-blue-600" />
        </div>
      ) : articles.length === 0 ? (
        <div className="text-center py-12 text-gray-500">
          <p>Нет статей</p>
        </div>
      ) : (
        <>
          <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-6">
            {articles.map((item) => (
              <ArticleCard key={item.id} article={item} />
            ))}
          </div>

          {/* Pagination */}
          {totalPages > 1 && (
            <div className="flex items-center justify-center gap-2 mt-8">
              <Button
                variant="outline"
                size="icon"
                disabled={page <= 1}
                onClick={() => {
                  const params = new URLSearchParams(searchParams);
                  params.set('page', String(page - 1));
                  setSearchParams(params);
                }}
              >
                <ChevronLeft className="h-4 w-4" />
              </Button>
              <span className="px-4 py-2 text-sm">
                Страница {page} из {totalPages}
              </span>
              <Button
                variant="outline"
                size="icon"
                disabled={page >= totalPages}
                onClick={() => {
                  const params = new URLSearchParams(searchParams);
                  params.set('page', String(page + 1));
                  setSearchParams(params);
                }}
              >
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
