import { usePublicPageReady } from '../utils/htmlPilot';
import { AdPreviewCatalogGrid } from '../components/AdLayoutPreview';
import { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { contentImageUrl } from '@/utils/media';
import publicApi from '../utils/api';
import { CatalogCoverCard, CatalogPagination, PageBreadcrumbs } from '../design-p4/PageFamily';
export default function QuizzesListPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [quizzes, setQuizzes] = useState([]);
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
    const fetchQuizzes = async () => {
      setLoading(true);
      setMetadataError(null);
      try {
        const res = await publicApi.getQuizzes({
          skip: (page - 1) * limit,
          limit,
          sort: '-published_at'
        });
        setQuizzes(res.data.items || []);
        setTotal(res.data.total || 0);
      } catch (err) {
        setMetadataError(err);
        console.error('Error fetching quizzes:', err);
      } finally {
        setLoading(false);
      }
    };
    fetchQuizzes();
  }, [page]);
  const totalPages = Math.ceil(total / limit);
  const onPage = nextPage => {
    const params = new URLSearchParams(searchParams);
    params.set('page', String(nextPage));
    setSearchParams(params);
  };
  return <div className="hp-family-page">
    <PageBreadcrumbs current="Квизы" />
    <h1 className="hp-family-heading">Квизы и тесты</h1>
    {loading ? <p className="hp-family-note" role="status">Загружаем квизы…</p> : metadataError ? <p className="hp-family-note" role="alert">Не удалось загрузить квизы. Обновите страницу.</p> : !quizzes.length ? <p className="hp-family-note">Нет квизов</p> : <>
            <AdPreviewCatalogGrid className="hp-family-grid">
              {quizzes.map(quiz => <CatalogCoverCard key={quiz._id || quiz.id || quiz.slug} title={quiz.title} to={`/quizzes/${quiz.slug}`} item={quiz} image={contentImageUrl(quiz, quiz.cover_image, quiz.image)}>
                {quiz.description && <p>{quiz.description}</p>}
                {quiz.questions_count > 0 && <p>Вопросов: {quiz.questions_count}</p>}
                {quiz.attempts_count > 0 && <p>Пройдено: {quiz.attempts_count}</p>}
              </CatalogCoverCard>)}
            </AdPreviewCatalogGrid>
            <CatalogPagination page={page} totalPages={totalPages} onPage={onPage} />
          </>}
  </div>;
}
