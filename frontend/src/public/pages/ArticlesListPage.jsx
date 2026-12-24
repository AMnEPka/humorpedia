import { usePublicPageReady } from '../utils/htmlPilot';
import { AdPreviewCatalogGrid } from '../components/AdLayoutPreview';
import { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import publicApi from '../utils/api';
import { contentImageUrl } from '@/utils/media';
import { CatalogCoverCard, CatalogPagination, PageBreadcrumbs } from '../design-p4/PageFamily';
export default function ArticlesListPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [articles, setArticles] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [metadataError, setMetadataError] = useState(null);
  const page = Math.max(1, Number.parseInt(searchParams.get('page'), 10) || 1);
  const limit = 12;
  usePublicPageReady({
    loading,
    error: metadataError
  });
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
  return <div className="hp-family-page">
    <PageBreadcrumbs current="Статьи" />
    <h1 className="hp-family-heading">Статьи</h1>
    {loading ? <p className="hp-family-note" role="status">Загружаем статьи…</p> : metadataError ? <p className="hp-family-note" role="alert">Не удалось загрузить статьи. Обновите страницу.</p> : !articles.length ? <p className="hp-family-note">Нет статей</p> : <>
            <AdPreviewCatalogGrid className="hp-family-grid">
              {articles.map(article => <CatalogCoverCard key={article._id || article.id || article.slug} title={article.title} to={`/articles/${article.slug}`} item={article} image={contentImageUrl(article, article.image, article.cover_image, article.poster)}>
                {article.excerpt && <p>{article.excerpt}</p>}
                {article.published_at && <p><time dateTime={article.published_at}>
                  {new Date(article.published_at).toLocaleDateString('ru-RU', {
                timeZone: 'Europe/Moscow'
              })}
                </time></p>}
                {typeof article.rating === 'number' && article.rating > 0 && <p>Оценка: {article.rating.toFixed(1)}</p>}
              </CatalogCoverCard>)}
            </AdPreviewCatalogGrid>
            <CatalogPagination page={page} totalPages={totalPages} onPage={onPage} />
          </>}
  </div>;
}
