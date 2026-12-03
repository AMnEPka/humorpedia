import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import publicApi from '../utils/api';
import { usePageTitle } from '@/utils/pageTitle';
import { selectVisibleModules } from '../components/moduleSelection';
import EditorialPage from '../design-p4/EditorialPage';
export default function NewsDetailPage() {
  const {
    slug
  } = useParams();
  const [news, setNews] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  usePageTitle(news?.title || (loading ? 'Новость' : error ? 'Новость не найдена' : 'Новость'));
  usePublicPageReady({
    loading,
    error: error
  });
  useEffect(() => {
    let active = true;
    const fetchNews = async () => {
      setLoading(true);
      setError('');
      try {
        const res = await publicApi.getNewsItem(slug);
        if (active) setNews(res.data);
      } catch (err) {
        if (active) setError('Новость не найдена');
      } finally {
        if (active) setLoading(false);
      }
    };
    fetchNews();
    return () => {
      active = false;
    };
  }, [slug]);
  if (loading) {
    return <div className="flex items-center justify-center min-h-[60vh]">
        <Loader2 className="h-8 w-8 animate-spin text-blue-600" />
      </div>;
  }
  if (error || !news) {
    return <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12 text-center">
        <p className="text-gray-500 mb-4">{error || 'Новость не найдена'}</p>
        <Button asChild>
          <Link to="/news">Вернуться к списку</Link>
        </Button>
      </div>;
  }
  {
    return <EditorialPage key={slug} kind="news" material={news} cover={news.cover_image} modules={selectVisibleModules(news.modules)} />;
  }
}
