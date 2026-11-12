import { isHtmlPilotEnabled, useHtmlPilotReady, beginPage, isHtmlPilotResultCurrent } from '../utils/htmlPilot';
import { useState, useEffect } from 'react';
import { useParams, Link, useLocation } from 'react-router-dom';
import { Loader2, Clock, MessageCircle, Share2, User } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { formatDistanceToNow } from 'date-fns';
import { ru } from 'date-fns/locale';
import publicApi from '../utils/api';
import { ModuleList } from '../components/ModuleRenderer';
import { usePageTitle } from '@/utils/pageTitle';
import { isGenericModule } from '@/moduleContract';
import ForeignAgentNotice from '../components/ForeignAgentNotice';
import RelatedArticles from '../components/RelatedArticles';
import RatingCard from '../components/RatingCard';
import { useDesignPilot } from '../design-p4/DesignPilot';
import EditorialPage from '../design-p4/EditorialPage';
import { EDITORIAL_SLUGS } from '../design-p4/editorialContent';

function isStandalonePoll(article, modules) {
  if ((article.old_urls || []).some(url => typeof url === 'string' && /(?:^|\/)oprosy(?:\/|$)/i.test(url))) return true;
  const content = modules.filter(module => module.type !== 'divider' && isGenericModule(module.type));
  return content.length === 1 && content[0].type === 'poll';
}

export default function ArticleDetailPage() {
  const { slug } = useParams();
  const { enabled: designPilot } = useDesignPilot();
  const { pathname, search, key: navigationKey } = useLocation();
  const pilot = isHtmlPilotEnabled();
  const pilotPathname = pilot ? pathname + search : null;
  const pilotNavigationKey = pilot ? navigationKey : null;
  const [pilotResult, setPilotResult] = useState(null);
  useHtmlPilotReady(pilotResult);
  const pilotWaiting = pilot && !isHtmlPilotResultCurrent(pilotResult, pilotPathname, navigationKey);
  const [article, setArticle] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  usePageTitle(article?.title || (loading ? 'Статья' : (error ? 'Статья не найдена' : 'Статья')), { enabled: !pilot });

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
        setPilotResult({ token: pageToken, status: 'ready', metadata: res.data.page_metadata ?? null });
      } catch (err) {
        if (!active) return;
        setError('Статья не найдена');
        setPilotResult({ token: pageToken, status: err?.response?.status === 404 ? 'not_found' : 'network_error', metadata: null });
      } finally {
        if (active) setLoading(false);
      }
    };
    fetchArticle();
    return () => { active = false; };
  }, [slug, pilot, pilotPathname, pilotNavigationKey]);

  if (loading || pilotWaiting) {
    return (
      <div className="flex items-center justify-center min-h-[60vh]">
        <Loader2 className="h-8 w-8 animate-spin text-blue-600" />
      </div>
    );
  }

  if (error || !article) {
    return (
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12 text-center">
        <p className="text-gray-500 mb-4">{error || 'Статья не найдена'}</p>
        <Button asChild>
          <Link to="/articles">Вернуться к списку</Link>
        </Button>
      </div>
    );
  }

  const formattedDate = article.published_at 
    ? formatDistanceToNow(new Date(article.published_at), { addSuffix: true, locale: ru })
    : '';
  const visibleModules = [...(article.modules || [])]
    .filter(module => module.visible !== false)
    .sort((a, b) => (a.order || 0) - (b.order || 0));
  const headerImageModule = visibleModules[0]?.type === 'image' ? visibleModules[0] : null;
  const featuredImageUrl = headerImageModule?.data?.url || article.cover_image?.url || article.image;
  const visibleContentModules = headerImageModule ? visibleModules.slice(1) : visibleModules;
  const contentModules = headerImageModule ? visibleContentModules : article.modules;
  const standalonePoll = isStandalonePoll(article, visibleContentModules);

  if (designPilot && !standalonePoll && slug === EDITORIAL_SLUGS.article && article.slug === slug) {
    const cover = headerImageModule?.data?.url ? headerImageModule.data : article.cover_image || article.image;
    return <EditorialPage key={slug} kind="article" material={article} cover={cover}
      modules={visibleContentModules} />;
  }

  return (
    <article className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      {/* Breadcrumb */}
      <nav className="mb-6">
        <ol className="flex items-center gap-2 text-sm text-gray-500">
          <li><Link to="/" className="hover:text-blue-600">Главная</Link></li>
          <li>/</li>
          <li><Link to="/articles" className="hover:text-blue-600">Статьи</Link></li>
          <li>/</li>
          <li className="text-gray-900 truncate max-w-[200px]">{article.title}</li>
        </ol>
      </nav>

      {/* Header */}
      <header className="mb-8">
        <h1 className="text-3xl md:text-4xl font-bold text-gray-900 mb-4">
          {article.title}
        </h1>
        
        <div className="flex flex-wrap items-center gap-4 text-sm text-gray-500">
          {(article.author_name || article.author) && (
            <div className="flex items-center gap-2">
              <User className="h-4 w-4" />
              <span>{article.author_name || article.author}</span>
            </div>
          )}
          <div className="flex items-center gap-2">
            <Clock className="h-4 w-4" />
            <span>{formattedDate}</span>
          </div>
          <div className="flex items-center gap-2">
            <MessageCircle className="h-4 w-4" />
            <span>{article.comments_count || 0} комментариев</span>
          </div>
        </div>

        {article.tags?.length > 0 && (
          <div className="flex flex-wrap gap-2 mt-4">
            {article.tags.map((tag, i) => (
              <Link key={i} to={`/tags/${encodeURIComponent(tag)}`}>
                <Badge variant="secondary" className="cursor-pointer hover:bg-blue-100">
                  {tag}
                </Badge>
              </Link>
            ))}
          </div>
        )}
      </header>

      {/* Featured Image */}
      {featuredImageUrl && (
        <div className="mb-8 rounded-xl overflow-hidden">
          <img 
            src={featuredImageUrl}
            alt={article.title}
            className="w-full h-auto"
          />
        </div>
      )}

      {/* Excerpt */}
      {article.excerpt && (
        <div className="text-xl text-gray-600 mb-8 font-medium leading-relaxed">
          {article.excerpt}
        </div>
      )}

      {/* Modules */}
      {contentModules && contentModules.length > 0 ? (
        <ModuleList modules={contentModules} />
      ) : article.content ? (
        <div 
          className="prose prose-lg prose-blue max-w-none"
          dangerouslySetInnerHTML={{ __html: article.content }}
        />
      ) : null}

      <ForeignAgentNotice visible={article.foreign_agent_notice} />
      {!standalonePoll && <RatingCard entityType="article" entityId={article._id || article.id} className="mt-8" />}
      <RelatedArticles contentType="article" contentId={article._id || article.id || article.slug} />

      {/* Share */}
      <div className="mt-12 pt-8 border-t">
        <Button 
          variant="outline" 
          onClick={() => {
            if (navigator.share) {
              navigator.share({ url: window.location.href, title: article.title });
            } else {
              navigator.clipboard.writeText(window.location.href);
              alert('Ссылка скопирована!');
            }
          }}
        >
          <Share2 className="mr-2 h-4 w-4" /> Поделиться
        </Button>
      </div>
    </article>
  );
}
