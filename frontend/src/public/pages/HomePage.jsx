import ImportantNewsMark from '../components/ImportantNewsMark';
import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect, useLayoutEffect, useRef } from 'react';
import { attachHomeNewsLayout } from './homeNewsLayout';
import { Link, useLocation } from 'react-router-dom';
import { ArrowRight, Shuffle } from 'lucide-react';
import publicApi from '../utils/api';
import HomePollCard, { isActiveHomePoll } from '../design-p4/HomePollCard';
import HomeSeasonSlider from './HomeSeasonSlider';
import FittedImage from '@/components/FittedImage';
import { contentImageUrl, personPhotoUrl, teamLogoUrl } from '@/utils/media';
import { teamSubtitle, teamUrl } from '@/utils/teams';
import { readHomeBootstrap } from '../utils/homeBootstrap';
import './HomePilot.css';

const dates = new Intl.DateTimeFormat('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric', timeZone: 'Europe/Moscow' });
const dateLabel = value => Number.isFinite(Date.parse(value)) ? dates.format(new Date(value)) : '';
const plural = new Intl.PluralRules('ru');
const questionLabels = { one: 'вопрос', few: 'вопроса', many: 'вопросов', other: 'вопроса' };
const randomKinds = {
  team: { title: teamSubtitle, path: teamUrl, image: teamLogoUrl },
  person: { title: () => 'Человек', path: item => `/people/${item.slug}`, image: personPhotoUrl },
  show: { title: () => 'Шоу', path: item => `/shows/${item.full_path || item.slug}`, image: item => contentImageUrl(item, item.poster, item.cover_image, item.image) },
  quiz: { title: item => item.questions_count > 0 ? `Квиз · ${item.questions_count} ${questionLabels[plural.select(item.questions_count)]}` : 'Квиз', path: item => `/quizzes/${item.slug}`, image: item => contentImageUrl(item, item.cover_image, item.poster, item.image) },
};
const CACHE_KEY = 'hp-home-random-v2';
const randomIdentity = (kind, item) => kind === 'show' ? item.full_path || item.slug : item.slug;
const automaticKinds = settings => settings.cards.filter(card => card.enabled && card.mode !== 'manual' && card.kind !== 'poll').map(card => card.kind);
function cachedPreference() {
  try {
    const cache = JSON.parse(sessionStorage.getItem(CACHE_KEY));
    if (!cache || Date.now() - cache.at > 30 * 60 * 1000 || !Array.isArray(cache.items)) return '';
    return cache.items.map(([kind, item]) => `${kind}:${randomIdentity(kind, item)}`).join(',');
  } catch { return ''; }
}
function rememberRandom(data) {
  try {
    const kinds = automaticKinds(data.settings);
    sessionStorage.setItem(CACHE_KEY, JSON.stringify({ at: Date.now(), signature: JSON.stringify(kinds), items: data.random.filter(([kind]) => kinds.includes(kind)) }));
  } catch { /* Недоступное хранилище не мешает подборке. */ }
}
function HomeNewsTitle({ item }) {
  if (item.important !== true) return item.title;
  const tail = String(item.title || '').match(/^([\s\S]*?)(\S+)\s*$/);
  if (!tail) return <ImportantNewsMark important />;
  return <>{tail[1]}<span className="hp-home-news-ending">{tail[2]}{'\u00a0'}<ImportantNewsMark important /></span></>;
}
function HomeSectionHeading({ id, title, to, linkLabel, children }) {
  return <div className="hp-p4-home-section-heading"><h2 id={id}>{title}</h2>
    {to && <Link to={to} className="hp-p4-editorial-link">{linkLabel} <ArrowRight size={16} aria-hidden="true" /></Link>}{children}
  </div>;
}
export default function HomePage() {
  const location = useLocation();
  const [initial] = useState(() => readHomeBootstrap(location.pathname + location.search));
  const [data, setData] = useState(initial);
  const [error, setError] = useState(null);
  const [shuffling, setShuffling] = useState(false);
  const [shuffleError, setShuffleError] = useState('');
  const editorialGrid = useRef(null);
  const shufflePending = useRef(false);
  const alive = useRef(true);
  const [poll, setPoll] = useState(initial?.poll ? { ...initial.poll, can_vote: false } : null);
  usePublicPageReady({ loading: !data && !error, error, serverRendered: Boolean(initial) });
  useEffect(() => {
    alive.current = true;
    if (!initial) publicApi.getHomeData({ prefer: cachedPreference() }).then(({ data: snapshot }) => {
      if (!alive.current) return;
      const restored = snapshot;
      setData(restored);
      rememberRandom(restored);
    }, reason => { if (alive.current) setError(reason); });
    else rememberRandom(initial);
    return () => { alive.current = false; };
  }, [initial]);
  const hasPoll = Boolean(data?.settings.random_enabled && data?.settings.cards.some(card => card.enabled && card.kind === 'poll'));
  useEffect(() => {
    if (!hasPoll) return undefined;
    let active = true;
    publicApi.getHomePoll().then(({ data: restored }) => { if (active) setPoll(isActiveHomePoll(restored) ? restored : null); }, () => { if (active) setPoll(null); });
    return () => { active = false; };
  }, [hasPoll]);
  useLayoutEffect(() => {
    if (!editorialGrid.current) return undefined;
    return attachHomeNewsLayout(editorialGrid.current);
  }, [data?.news, data?.articles, data?.recent_updates, data?.settings.news.enabled, data?.settings.articles.enabled]);
  async function shuffle() {
    if (shufflePending.current) return;
    shufflePending.current = true;
    setShuffling(true);
    setShuffleError('');
    try {
      const exclude = data.random.filter(([kind]) => automaticKinds(data.settings).includes(kind)).map(([kind, item]) => `${kind}:${randomIdentity(kind, item)}`).join(',');
      const { data: fresh } = await publicApi.getHomeData({ exclude });
      if (!alive.current) return;
      setData(current => {
        const next = { ...current,
          settings: { ...current.settings, cards: fresh.settings.cards, random_enabled: fresh.settings.random_enabled, random_title: fresh.settings.random_title },
          random: fresh.random,
        };
        rememberRandom(next);
        return next;
      });
    } catch { if (alive.current) setShuffleError('Не удалось обновить подборку. Попробуйте ещё раз.'); }
    finally { shufflePending.current = false; if (alive.current) setShuffling(false); }
  }
  if (error && !data) return <p role="alert">Не удалось загрузить главную страницу.</p>;
  if (!data) return <p className="hp-public-loading" role="status">Загрузка страницы…</p>;
  const settings = data.settings;
  const canShuffle = automaticKinds(settings).length > 0;
  return <div className="hp-p4-home">
    <h1 className="sr-only">{settings.title}</h1>
    {settings.links.length > 0 && <nav className="hp-p4-home-quick-links" aria-label="Каталоги">{settings.links.map(({ path, label }, index) => <Link to={path} key={`${path}-${index}`}>{label}</Link>)}</nav>}
    <HomeSeasonSlider seasons={data.seasons || []} />
    {settings.random_enabled && (data.random.length > 0 || poll) && <section className="hp-p4-home-section hp-p4-home-discovery" aria-labelledby="p4-home-random">
      <HomeSectionHeading id="p4-home-random" title={settings.random_title}>
        {canShuffle && <button type="button" className="hp-p4-editorial-link hp-home-shuffle" onClick={shuffle} aria-disabled={shuffling}><Shuffle size={18} aria-hidden="true" />{shuffling ? 'Обновляем…' : 'Ещё наугад'}</button>}
      </HomeSectionHeading>
      <div className="hp-p4-home-random" aria-busy={shuffling}>
        {settings.cards.filter(card => card.enabled).map(({ kind: type, label }) => {
          if (type === 'poll') return poll && <HomePollCard key={poll.id} poll={poll} label={label || undefined} onChange={setPoll} />;
          const item = data.random.find(([kind]) => kind === type)?.[1];
          if (!item) return null;
          const kind = randomKinds[type];
          return <Link key={type} className={`hp-p4-home-card hp-p4-home-card--${type}`} to={kind.path(item)}>
            <FittedImage src={kind.image(item)} fallbackKey={item} className="hp-p4-home-cover" fit={type === 'quiz' ? 'contain' : 'cover'} />
            <div><small>{label || kind.title(item)}</small><h3>{item.title || item.name}</h3></div>
          </Link>;
        })}
      </div>
      {shuffleError && <p role="alert">{shuffleError}</p>}
    </section>}
    {(settings.news.enabled || settings.articles.enabled || data.recent_updates?.length > 0) && <div ref={editorialGrid} className={`hp-p4-home-grid${settings.news.enabled && (settings.articles.enabled || data.recent_updates?.length > 0) ? '' : ' hp-p4-home-grid--single'}`}>
      {settings.news.enabled && <section aria-labelledby="p4-home-news">
        <HomeSectionHeading id="p4-home-news" title={settings.news.title} to="/news" linkLabel={settings.news.more_label} />
        {data.news.length > 0 ? <ul className="hp-p4-news-list" data-mode={settings.news.mode}>{data.news.map(item => <li key={item.id || item.slug}><Link to={`/news/${item.slug}`}>
          <time dateTime={item.published_at}>{dateLabel(item.published_at)}</time><strong><HomeNewsTitle item={item} /></strong>
        </Link></li>)}</ul> : <p>Нет новостей</p>}
      </section>}
      {(settings.articles.enabled || data.recent_updates?.length > 0) && <div className="hp-home-editorial-right">
      {settings.articles.enabled && <section aria-labelledby="p4-home-articles">
        <HomeSectionHeading id="p4-home-articles" title={settings.articles.title} to="/articles" linkLabel={settings.articles.more_label} />
        {data.articles.length > 0 ? <div className="hp-p4-article-links">{data.articles.map(article => <Link className="hp-p4-home-card" key={article.id || article.slug} to={`/articles/${article.slug}`}>
          <FittedImage src={contentImageUrl(article, article.cover_image, article.image, article.poster)} fallbackKey={article} className="hp-p4-home-cover" fit="cover" />
          <div><h3>{article.title}</h3><time dateTime={article.published_at}>{dateLabel(article.published_at)}</time></div>
        </Link>)}</div> : <p>Нет статей</p>}
      </section>}
    {data.recent_updates?.length > 0 && <section className="hp-p4-home-updates" aria-labelledby="p4-home-updates">
      <HomeSectionHeading id="p4-home-updates" title="Недавно обновлено" />
      <ul className="hp-home-update-cards">{data.recent_updates.map(item => <li key={item.path}><span className="hp-home-update-kind">{item.kind}</span><div className="hp-home-update-text"><Link to={item.path}>{item.title}</Link><p>{item.reason}</p></div><time dateTime={item.at}>{dateLabel(item.at)}</time></li>)}</ul>
      </section>}
      </div>}
    </div>}
  </div>;
}
