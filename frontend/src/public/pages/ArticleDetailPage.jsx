import { isHtmlPilotEnabled, useHtmlPilotReady, beginPage, isHtmlPilotResultCurrent } from '../utils/htmlPilot';
import { useState, useEffect } from 'react';
import { useParams, Link, useLocation } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { formatDistanceToNow } from 'date-fns';
import { ru } from 'date-fns/locale';
import publicApi from '../utils/api';
import { usePageTitle } from '@/utils/pageTitle';
import { isGenericModule } from '@/moduleContract';
import EditorialPage from '../design-p4/EditorialPage';
function isStandalonePoll(article, modules) {
  if ((article.old_urls || []).some(url => typeof url === 'string' && /(?:^|\/)oprosy(?:\/|$)/i.test(url))) return true;
  const content = modules.filter(module => module.type !== 'divider' && isGenericModule(module.type));
  return content.length === 1 && content[0].type === 'poll';
}
export default function ArticleDetailPage() {
  const {
    slug
  } = useParams();
  const {
    pathname,
    search,
    key: navigationKey
  } = useLocation();
  const pilot = isHtmlPilotEnabled();
  const pilotPathname = pilot ? pathname + search : null;
  const pilotNavigationKey = pilot ? navigationKey : null;
  const [pilotResult, setPilotResult] = useState(null);
  useHtmlPilotReady(pilotResult);
  const pilotWaiting = pilot && !isHtmlPilotResultCurrent(pilotResult, pilotPathname, navigationKey);
  const [article, setArticle] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  usePageTitle(article?.title || (loading ? 'Статья' : error ? 'Статья не найдена' : 'Статья'), {
    enabled: !pilot
  });
  useEffect(() => {
    let active = true;
    const pageToken = pilot ? beginPage(pilotPathname, pilotNavigationKey) : null;
    const fetchArticle = async () => {
      setLoading(true);
      setError('');
      try {
        const res = await publicApi.getArticle(slug);
        if (!active) return;
        setArticle(res.data);
        setPilotResult({
          token: pageToken,
          status: 'ready',
          metadata: res.data.page_metadata ?? null
        });
      } catch (err) {
        if (!active) return;
        setError('Статья не найдена');
        setPilotResult({
          token: pageToken,
          status: err?.response?.status === 404 ? 'not_found' : 'network_error',
          metadata: null
        });
      } finally {
        if (active) setLoading(false);
      }
    };
    fetchArticle();
    return () => {
      active = false;
    };
  }, [slug, pilot, pilotPathname, pilotNavigationKey]);
  if (loading || pilotWaiting) {
    return <div className="flex items-center justify-center min-h-[60vh]">
        <Loader2 className="h-8 w-8 animate-spin text-blue-600" />
      </div>;
  }
  if (error || !article) {
    return <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12 text-center">
        <p className="text-gray-500 mb-4">{error || 'Статья не найдена'}</p>
        <Button asChild>
          <Link to="/articles">Вернуться к списку</Link>
        </Button>
      </div>;
  }
  const formattedDate = article.published_at ? formatDistanceToNow(new Date(article.published_at), {
    addSuffix: true,
    locale: ru
  }) : '';
  const visibleModules = [...(article.modules || [])].filter(module => module.visible !== false).sort((a, b) => (a.order || 0) - (b.order || 0));
  const headerImageModule = visibleModules[0]?.type === 'image' ? visibleModules[0] : null;
  const featuredImageUrl = headerImageModule?.data?.url || article.cover_image?.url || article.image;
  const visibleContentModules = headerImageModule ? visibleModules.slice(1) : visibleModules;
  const contentModules = headerImageModule
    ? (article.modules || []).filter(module => module !== headerImageModule)
    : article.modules;
  const standalonePoll = isStandalonePoll(article, visibleContentModules);
  {
    const cover = headerImageModule?.data?.url ? headerImageModule.data : article.cover_image?.url ? article.cover_image : article.image;
    return <EditorialPage key={slug} kind="article" material={article} cover={cover} modules={visibleContentModules}
      allowLegacyContent={!contentModules?.length} showRating={!standalonePoll} />;
  }
}
