import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect, useLayoutEffect, useRef } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, Sparkles, Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import publicApi from '../utils/api';
import NewsCard from '../components/NewsCard';
import ArticleCard from '../components/ArticleCard';
import { useDesignPilot } from '../design-p4/DesignPilot';
import HomePollCard, { isActiveHomePoll } from '../design-p4/HomePollCard';
import FittedImage from '@/components/FittedImage';
import { contentImageUrl, isPlaceholderMedia, personPhotoUrl, teamLogoUrl } from '@/utils/media';
import { teamSubtitle, teamUrl } from '@/utils/teams';
import './HomePilot.css';

const dateFormat = new Intl.DateTimeFormat('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'Europe/Moscow' });
const questionPlural = new Intl.PluralRules('ru');
const questionLabels = { one: 'вопрос', few: 'вопроса', many: 'вопросов', other: 'вопроса' };
const articleCover = item => contentImageUrl(item, item.cover_image, item.image, item.poster);
const minimumNews = 10;
const defaultHomepage = {
  title: 'Энциклопедия юмора',
  links: [{ label: 'Люди', path: '/people' }, { label: 'Команды', path: '/teams' }, { label: 'Шоу', path: '/shows' }, { label: 'КВН', path: '/kvn' }],
  news: { title: 'Новости', more_label: 'Все новости', enabled: true, mode: 'auto' },
  articles: { title: 'Статьи', more_label: 'Все статьи', enabled: true, mode: 'auto' },
  random_title: 'Наугад', random_enabled: true,
  cards: ['team', 'person', 'show', 'poll', 'quiz'].map(kind => ({ kind, enabled: true, mode: 'auto' })),
};

const randomKinds = {
  team: {
    title: teamSubtitle,
    path: teamUrl,
    image: teamLogoUrl,
  },
  person: {
    title: () => 'Человек',
    path: item => `/people/${item.slug}`,
    image: personPhotoUrl,
    detail: item => publicApi.getPerson(item.slug),
  },
  show: {
    title: () => 'Шоу',
    path: item => `/shows/${item.full_path || item.slug}`,
    image: item => contentImageUrl(item, item.poster, item.cover_image, item.image),
    detail: item => publicApi.getShowByPath(item.full_path || item.slug),
  },
  quiz: {
    title: item => item.questions_count > 0
      ? `Квиз · ${item.questions_count} ${questionLabels[questionPlural.select(item.questions_count)]}` : 'Квиз',
    path: item => `/quizzes/${item.slug}`,
    image: item => contentImageUrl(item, item.cover_image, item.poster, item.image),
    detail: item => publicApi.getQuiz(item.slug),
  },
};

function selectPilotArticles(items) {
  const withCovers = [];
  const withoutCovers = [];
  for (const item of items) {
    (isPlaceholderMedia(articleCover(item)) ? withoutCovers : withCovers).push(item);
  }
  return [...withCovers, ...withoutCovers].slice(0, 4);
}

function fitNewsToArticles(editorial, newsList, articleGrid) {
  const rows = [...newsList.children];
  const desktop = window.matchMedia('(min-width: 681px)');
  const showRows = count => rows.forEach((row, index) => { row.hidden = index >= count; });
  function fit() {
    if (!desktop.matches) {
      showRows(minimumNews);
      return;
    }
    editorial.classList.add('hp-p4-home-grid--measuring');
    showRows(rows.length);
    const listStyle = window.getComputedStyle(newsList);
    const available = articleGrid.getBoundingClientRect().bottom - newsList.getBoundingClientRect().top
      - parseFloat(listStyle.borderTopWidth) - parseFloat(listStyle.borderBottomWidth);
    let count = 0;
    let used = 0;
    for (const row of rows) {
      used += row.getBoundingClientRect().height;
      if (used > available + 0.5) break;
      count += 1;
    }
    showRows(Math.max(minimumNews, count));
    editorial.classList.remove('hp-p4-home-grid--measuring');
  }

  let frame = 0;
  const schedule = () => {
    if (frame) return;
    frame = window.requestAnimationFrame(() => { frame = 0; fit(); });
  };
  fit();
  window.addEventListener('resize', schedule);
  const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(schedule) : null;
  observer?.observe(articleGrid);
  document.fonts?.addEventListener('loadingdone', schedule);
  return () => {
    window.removeEventListener('resize', schedule);
    window.cancelAnimationFrame(frame);
    observer?.disconnect();
    document.fonts?.removeEventListener('loadingdone', schedule);
  };
}

async function randomHomeItem(type) {
  if (type === 'team') {
    const { data } = await publicApi.getTeamsByCategory('kvn', { limit: 1, status: 'published' });
    const skip = Math.floor(Math.random() * (data.total || 0));
    const page = skip ? (await publicApi.getTeamsByCategory('kvn', { limit: 1, skip, status: 'published' })).data : data;
    return page.items?.[0] ? [type, page.items[0]] : null;
  }
  const { data } = await publicApi.getRandomContent(type, { published_only: true });
  if (!data?.slug) return null;
  try {
    const { data: details } = await randomKinds[type].detail(data);
    return [type, { ...data, ...details }];
  } catch {
    return [type, data];
  }
}

function HomeSectionHeading({ id, title, to, linkLabel }) {
  return <div className="hp-p4-home-section-heading">
    <h2 id={id}>{title}</h2>
    {to && <Link to={to} className="hp-p4-editorial-link">{linkLabel} <ArrowRight size={16} aria-hidden="true" /></Link>}
  </div>;
}

export default function HomePage() {
  const { enabled: designPilot } = useDesignPilot();
  const [news, setNews] = useState([]);
  const [articles, setArticles] = useState([]);
  const [randomArticle, setRandomArticle] = useState(null);
  const [loading, setLoading] = useState(true);
  const [metadataError, setMetadataError] = useState(null);
  const [pilotRandom, setPilotRandom] = useState([]);
  const [homePoll, setHomePoll] = useState(null);
  const [homepage, setHomepage] = useState(null);
  const editorialRef = useRef(null);
  const newsRef = useRef(null);
  const articleRef = useRef(null);

  usePublicPageReady({loading, error: metadataError});

  useLayoutEffect(() => {
    if (homepage?.news.mode === 'manual' || !editorialRef.current || !newsRef.current || !articleRef.current || !window.matchMedia) return undefined;
    return fitNewsToArticles(editorialRef.current, newsRef.current, articleRef.current);
  }, [designPilot, loading, metadataError, news, articles, homepage]);

  useEffect(() => {
    if (!designPilot) return undefined;
    let active = true;
    const request = publicApi.getHomepage?.();
    Promise.resolve(request).then(response => response?.data || defaultHomepage, () => defaultHomepage)
      .then(settings => { if (active) setHomepage(settings); });
    return () => { active = false; };
  }, [designPilot]);

  useEffect(() => {
    if (!designPilot || !homepage?.random_enabled) return undefined;
    let active = true;
    const enabledCards = homepage.cards.filter(card => card.enabled);
    const pollRequest = enabledCards.some(card => card.kind === 'poll')
      ? publicApi.getHomePoll().then(({ data }) => isActiveHomePoll(data) ? data : null, () => null) : null;
    const randomRequest = Promise.allSettled(enabledCards.filter(card => card.kind !== 'poll').map(card =>
      card.mode === 'manual' ? (card.item ? [card.kind, card.item] : null) : randomHomeItem(card.kind)));
    Promise.all([pollRequest, randomRequest]).then(([poll, results]) => {
      if (!active) return;
      setHomePoll(poll);
      setPilotRandom(results.flatMap(result => result.status === 'fulfilled' && result.value ? [result.value] : []));
    });
    return () => { active = false; };
  }, [designPilot, homepage]);

  useEffect(() => {
    if (designPilot && !homepage) return undefined;
    let active = true;
    const fetchData = async () => {
      setLoading(true);
      setMetadataError(null);
      try {
        const [newsItems, articleItems] = await Promise.all(designPilot ? [
          !homepage.news.enabled || homepage.news.mode === 'manual'
            ? (homepage.news.items || []) : publicApi.getNews({ limit: 12, sort: '-published_at', status: 'published' }).then(({ data }) => data.items || []),
          !homepage.articles.enabled || homepage.articles.mode === 'manual'
            ? (homepage.articles.items || []) : publicApi.getArticles({ limit: 6, sort: '-published_at', status: 'published' }).then(({ data }) => selectPilotArticles(data.items || [])),
        ] : [publicApi.getNews({ limit: 10, sort: '-published_at' }).then(({ data }) => data.items || []),
          publicApi.getPopularArticles(5).then(({ data }) => data.items || [])]);
        if (!active) return;
        setNews(designPilot && homepage.news.mode !== 'manual' ? [...newsItems].sort((left, right) =>
          (Date.parse(right.published_at) || 0) - (Date.parse(left.published_at) || 0)) : newsItems);
        setArticles(articleItems);
        if (!designPilot) publicApi.getRandomArticle().then(({ data }) => {
          if (active) setRandomArticle(data);
        }).catch(() => {});
      } catch (err) {
        if (active) setMetadataError(err);
      } finally {
        if (active) setLoading(false);
      }
    };
    fetchData();
    return () => { active = false; };
  }, [designPilot, homepage]);

  if (loading || (designPilot && !homepage)) {
    return (
      <div className="flex items-center justify-center min-h-[60vh]">
        <Loader2 className="h-8 w-8 animate-spin text-blue-600" />
      </div>
    );
  }

  if (designPilot) return <div className="hp-p4-home">
    <h1 className="sr-only">{homepage.title}</h1>
    {homepage.links.length > 0 && <nav className="hp-p4-home-quick-links" aria-label="Каталоги">
      {homepage.links.map(({ path, label }, index) => <Link to={path} key={`${path}-${index}`}>{label}</Link>)}
    </nav>}
    {metadataError && <p role="alert">Не удалось загрузить новости и статьи.</p>}
    {!metadataError && (homepage.news.enabled || homepage.articles.enabled) && <div className={`hp-p4-home-grid${homepage.news.enabled && homepage.articles.enabled ? '' : ' hp-p4-home-grid--single'}`} ref={editorialRef}>
      {homepage.news.enabled && <section aria-labelledby="p4-home-news">
        <HomeSectionHeading id="p4-home-news" title={homepage.news.title} to="/news" linkLabel={homepage.news.more_label} />
        {news.length > 0 ? <ul className="hp-p4-news-list" data-mode={homepage.news.mode} ref={newsRef}>{news.map(item => <li key={item.id || item.slug}>
          <Link to={`/news/${item.slug}`}>
            <time dateTime={item.published_at}>{Number.isFinite(Date.parse(item.published_at)) ? dateFormat.format(new Date(item.published_at)) : ''}</time>
            <strong>{item.title}</strong>
          </Link>
        </li>)}</ul> : <p>Нет новостей</p>}
      </section>}
      {homepage.articles.enabled && <section aria-labelledby="p4-home-articles">
        <HomeSectionHeading id="p4-home-articles" title={homepage.articles.title} to="/articles" linkLabel={homepage.articles.more_label} />
        {articles.length > 0 ? <div className="hp-p4-article-links" ref={articleRef}>
          {articles.map(article => <Link className="hp-p4-home-card" key={article.id || article.slug} to={`/articles/${article.slug}`}>
            <FittedImage src={articleCover(article)} fallbackKey={article} className="hp-p4-home-cover" fit="cover" />
            <div>
              <h3>{article.title}</h3>
              {article.excerpt && <p>{article.excerpt}</p>}
            </div>
          </Link>)}
        </div> : <p>Нет статей</p>}
      </section>}
    </div>}
    {homepage.random_enabled && (pilotRandom.length > 0 || homePoll) && <section className="hp-p4-home-section" aria-labelledby="p4-home-random">
      <HomeSectionHeading id="p4-home-random" title={homepage.random_title} />
      <div className="hp-p4-home-random">
        {homepage.cards.filter(card => card.enabled).map(({ kind: type, label }) => {
          if (type === 'poll') return homePoll && <HomePollCard key={homePoll.id} poll={homePoll} label={label || undefined} onChange={setHomePoll} />;
          const item = pilotRandom.find(([kind]) => kind === type)?.[1];
          if (!item) return null;
          const kind = randomKinds[type];
          return <Link key={type} className={`hp-p4-home-card hp-p4-home-card--${type}`} to={kind.path(item)}>
            <FittedImage src={kind.image(item)} fallbackKey={item} className="hp-p4-home-cover" fit={type === 'quiz' ? 'contain' : 'cover'} />
            <div><small>{label || kind.title(item)}</small><h3>{item.title || item.name}</h3></div>
          </Link>;
        })}
      </div>
    </section>}
  </div>;

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      {/* Hero Section */}
      <section className="mb-12">
        <div className="bg-gradient-to-r from-blue-600 to-blue-800 rounded-2xl p-8 md:p-12 text-white">
          <h1 className="text-3xl md:text-4xl font-bold mb-4">
            Добро пожаловать в Humorpedia
          </h1>
          <p className="text-blue-100 text-lg max-w-2xl mb-6">
            Энциклопедия юмора — всё о КВН, комедийных шоу, командах и людях, 
            которые дарят нам смех.
          </p>
          <div className="flex flex-wrap gap-3">
            <Button asChild variant="secondary" size="lg">
              <Link to="/kvn/teams">Команды КВН</Link>
            </Button>
            <Button asChild variant="outline" size="lg" className="bg-transparent border-white text-white hover:bg-white/10">
              <Link to="/people">Люди</Link>
            </Button>
          </div>
        </div>
      </section>

      <div className="grid lg:grid-cols-3 gap-8">
        {/* News Section */}
        <section className="lg:col-span-1">
          <div className="flex items-center justify-between mb-6">
            <h2 className="text-2xl font-bold text-gray-900">Новости</h2>
            <Button asChild variant="ghost" size="sm">
              <Link to="/news">
                Все <ArrowRight className="ml-1 h-4 w-4" />
              </Link>
            </Button>
          </div>
          <Card>
            <CardContent className="p-2">
              {news.length === 0 ? (
                <p className="text-center py-8 text-gray-500">Нет новостей</p>
              ) : (
                <div className="divide-y">
                  {news.map((item) => (
                    <NewsCard key={item.id} news={item} compact />
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </section>

        {/* Articles Section */}
        <section className="lg:col-span-2">
          <div className="flex items-center justify-between mb-6">
            <h2 className="text-2xl font-bold text-gray-900">Популярные статьи</h2>
            <Button asChild variant="ghost" size="sm">
              <Link to="/articles">
                Все статьи <ArrowRight className="ml-1 h-4 w-4" />
              </Link>
            </Button>
          </div>
          
          {articles.length === 0 ? (
            <Card>
              <CardContent className="py-12 text-center text-gray-500">
                Нет статей
              </CardContent>
            </Card>
          ) : (
            <div className="space-y-6">
              {articles.slice(0, 1).map((article) => (
                <ArticleCard key={article.id} article={article} featured />
              ))}
              <div className="grid md:grid-cols-2 gap-6">
                {articles.slice(1).map((article) => (
                  <ArticleCard key={article.id} article={article} />
                ))}
              </div>
            </div>
          )}
        </section>
      </div>

      {/* Random Article Section */}
      {randomArticle && (
        <section className="mt-12">
          <div className="flex items-center gap-2 mb-6">
            <Sparkles className="h-6 w-6 text-amber-500" />
            <h2 className="text-2xl font-bold text-gray-900">Случайная статья</h2>
          </div>
          <ArticleCard article={randomArticle} featured />
        </section>
      )}
    </div>
  );
}
