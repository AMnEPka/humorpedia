import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect, useLayoutEffect, useRef } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Loader2, ChevronLeft, ChevronRight } from 'lucide-react';
import { Button } from '@/components/ui/button';
import FittedImage from '@/components/FittedImage';
import { contentImageUrl, personPhotoUrl, teamLogoUrl } from '@/utils/media';
import { contentHref } from '../components/AdditionalModules';
import { useDesignPilot } from '../design-p4/DesignPilot';
import publicApi from '../utils/api';
import NewsCard from '../components/NewsCard';
import './NewsListPilot.css';

const dateFormat = new Intl.DateTimeFormat('ru-RU', {
  day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'Europe/Moscow',
});

const randomPageKinds = [
  { type: 'article', label: 'Статья', list: publicApi.getArticles,
    image: item => contentImageUrl(item, item.cover_image, item.image, item.poster) },
  { type: 'person', label: 'Человек', list: publicApi.getPeople, image: personPhotoUrl },
  { type: 'show', label: 'Шоу', list: publicApi.getShows,
    image: item => contentImageUrl(item, item.poster, item.cover_image, item.image) },
  { type: 'team', label: 'Команда КВН', list: params => publicApi.getTeamsByCategory('kvn', params), image: teamLogoUrl },
];

async function samplePublishedPage(kind) {
  const params = { status: 'published', limit: 1 };
  const { data: first } = await kind.list(params);
  const skip = Math.floor(Math.random() * (first.total || 0));
  const page = skip ? (await kind.list({ ...params, skip })).data : first;
  const item = page.items?.[0];
  const href = contentHref(item, kind.type);
  if (item?.status !== 'published' || !href) return null;
  const title = item.title || item.name || item.full_name;
  return title ? { href, title, label: kind.label, image: kind.image(item), item } : null;
}

function RandomPages() {
  const [pages, setPages] = useState([]);
  const listRef = useRef(null);

  useEffect(() => {
    let active = true;
    Promise.allSettled(randomPageKinds.map(samplePublishedPage)).then(results => {
      if (!active) return;
      const available = results.flatMap(result => result.status === 'fulfilled' && result.value ? [result.value] : []);
      const first = Math.floor(Math.random() * available.length);
      setPages([...available.slice(first), ...available.slice(0, first)]);
    });
    return () => { active = false; };
  }, []);

  useLayoutEffect(() => {
    const list = listRef.current;
    if (!list || !window.matchMedia) return undefined;
    const cards = [...list.children];
    const singleColumn = window.matchMedia('(max-width: 760px)');

    const fit = () => {
      cards.forEach(card => { card.hidden = false; });
      if (singleColumn.matches) return;
      // Use document coordinates so resizing from further down the feed gives the same result.
      let remaining = window.innerHeight - window.scrollY - list.getBoundingClientRect().top;
      const gap = parseFloat(window.getComputedStyle(list).rowGap) || 0;
      const fits = cards.map(card => {
        const { height } = card.getBoundingClientRect();
        if (height > remaining) return false;
        remaining -= height + gap;
        return true;
      });
      cards.forEach((card, index) => { card.hidden = !fits[index]; });
    };

    let resizeFrame = 0;
    const scheduleFit = () => {
      cancelAnimationFrame(resizeFrame);
      // A viewport-height change can reach the card's computed CSS after resize.
      resizeFrame = requestAnimationFrame(() => {
        resizeFrame = requestAnimationFrame(fit);
      });
    };
    fit();
    scheduleFit();
    window.addEventListener('resize', scheduleFit);
    document.fonts?.addEventListener('loadingdone', scheduleFit);
    return () => {
      cancelAnimationFrame(resizeFrame);
      window.removeEventListener('resize', scheduleFit);
      document.fonts?.removeEventListener('loadingdone', scheduleFit);
    };
  }, [pages]);

  if (!pages.length) return null;
  return <aside className="hp-p4-news-random" aria-labelledby="p4-news-random">
    <h2 id="p4-news-random">Наугад</h2>
    <ul ref={listRef}>
      {pages.map(({ href, title, label, image, item }) => <li key={href}>
        <Link className="hp-p4-home-card" to={href}>
          <FittedImage src={image} fallbackKey={item} className="hp-p4-home-cover" />
          <div><small>{label}</small><h3>{title}</h3></div>
        </Link>
      </li>)}
    </ul>
  </aside>;
}

export default function NewsListPage() {
  const { enabled: designPilot } = useDesignPilot();
  const [searchParams, setSearchParams] = useSearchParams();
  const [news, setNews] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [metadataError, setMetadataError] = useState(null);
  
  const page = Math.max(1, Number.parseInt(searchParams.get('page'), 10) || 1);
  const limit = 12;

  usePublicPageReady({loading, error: metadataError});

  useEffect(() => {
    let active = true;
    const fetchNews = async () => {
      setLoading(true);
      setMetadataError(null);
      try {
        const res = await publicApi.getNews({ 
          skip: (page - 1) * limit,
          limit,
          sort: '-published_at' 
        });
        if (!active) return;
        setNews(res.data.items || []);
        setTotal(res.data.total || 0);
      } catch (err) {
        if (!active) return;
        setMetadataError(err);
        console.error('Error fetching news:', err);
      } finally {
        if (active) setLoading(false);
      }
    };
    fetchNews();
    return () => { active = false; };
  }, [page]);

  const totalPages = Math.ceil(total / limit);

  const changePage = (nextPage) => {
    const params = new URLSearchParams(searchParams);
    params.set('page', String(nextPage));
    setSearchParams(params);
  };

  const feed = loading ? (
    <div className="flex items-center justify-center min-h-[40vh]" role="status" aria-label="Загрузка новостей">
      <Loader2 className="h-8 w-8 animate-spin text-blue-600" />
    </div>
  ) : designPilot && metadataError ? (
    <p role="alert">Не удалось загрузить новости.</p>
  ) : news.length === 0 ? (
    <div className="text-center py-12 text-gray-500"><p>Нет новостей</p></div>
  ) : (
    <>
      {designPilot ? (
        <ul className="hp-p4-news-list">
          {news.map(item => <li key={item.id || item.slug}>
            <Link to={`/news/${item.slug}`}>
              {Number.isFinite(Date.parse(item.published_at)) && <time dateTime={item.published_at}>
                {dateFormat.format(new Date(item.published_at))}
              </time>}
              <strong>{item.title}</strong>
            </Link>
          </li>)}
        </ul>
      ) : (
        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-6">
          {news.map(item => <NewsCard key={item.id} news={item} />)}
        </div>
      )}

      {totalPages > 1 && (
        <nav className="flex items-center justify-center gap-2 mt-8" aria-label="Страницы новостей">
          <Button variant="outline" size="icon" aria-label="Предыдущая страница"
            disabled={page <= 1} onClick={() => changePage(page - 1)}>
            <ChevronLeft className="h-4 w-4" />
          </Button>
          <span className="px-4 py-2 text-sm">Страница {page} из {totalPages}</span>
          <Button variant="outline" size="icon" aria-label="Следующая страница"
            disabled={page >= totalPages} onClick={() => changePage(page + 1)}>
            <ChevronRight className="h-4 w-4" />
          </Button>
        </nav>
      )}
    </>
  );

  return (
    <div className={designPilot ? 'hp-p4-news-index' : 'max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8'}>
      <nav className="mb-6" aria-label="Хлебные крошки">
        <ol className="flex items-center gap-2 text-sm text-gray-500">
          <li><Link to="/" className="hover:text-blue-600">Главная</Link></li>
          <li aria-hidden="true">/</li>
          <li className="text-gray-900" aria-current="page">Новости</li>
        </ol>
      </nav>

      <h1 className="text-3xl font-bold text-gray-900 mb-8">Новости</h1>

      {designPilot ? <div className="hp-p4-news-columns">
        <div>{feed}</div>
        <RandomPages />
      </div> : feed}
    </div>
  );
}
