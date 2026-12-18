import NewsSources from '../components/NewsSources';
import { ArticleTableHtml } from '../components/ArticleTables';
import { usePublicPreview } from '../utils/previewMode';
import ImportantNewsMark from '../components/ImportantNewsMark';
import { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowRight } from 'lucide-react';
import { Link } from 'react-router-dom';
import { isPlaceholderMedia, mediaUrl } from '@/utils/media';
import ForeignAgentNotice from '../components/ForeignAgentNotice';
import ModuleRenderer from '../components/ModuleRenderer';
import RatingCard from '../components/RatingCard';
import { publicApi } from '../utils/api';
import PilotTags from './PilotTags';
import { TeamTitle } from './TeamProfile';
import TeamProfileToc from './TeamProfileToc';
import { buildEditorialArticle, buildEditorialModules, buildEditorialNews, EDITORIAL_SLUGS } from './editorialContent';
import RelatedArticles from '../components/RelatedArticles';
import './TeamProfile.css';
import './EditorialPage.css';

const DATE_FORMAT = new Intl.DateTimeFormat('ru', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'Europe/Moscow' });
const EMPTY_SECTIONS = [];
const RELATED_MATERIAL = {
  article: { label: 'Статья', title: 'Открытый блог о финале «Звёзд»', href: `/articles/${EDITORIAL_SLUGS.article}` },
  news: { label: 'Новость', title: 'Итоги второго сезона «Звёзд»', href: `/news/${EDITORIAL_SLUGS.news}` },
};
const RELATED_SEASON = { label: 'Сезон', title: 'Звёзды на НТВ · 2-й сезон', href: '/shows/zvezdy-ntv/season2' };

function PublicationDate({ value }) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isFinite(date.getTime())
    ? <time dateTime={value}>{DATE_FORMAT.format(date).replace(/\sг\.$/u, '')}</time> : null;
}

function EditorialRelated({ kind }) {
  const other = kind === 'article' ? 'news' : 'article';
  const [linked, setLinked] = useState(null);
  useEffect(() => {
    let active = true;
    const request = other === 'article' ? publicApi.getArticle(EDITORIAL_SLUGS.article) : publicApi.getNewsItem(EDITORIAL_SLUGS.news);
    request.then(({ data }) => { if (active) setLinked({ title: data.title, important: other === 'news' && data.important }); }).catch(() => {});
    return () => { active = false; };
  }, [other]);

  const otherMaterial = RELATED_MATERIAL[other];
  return <section className="hp-editorial-related" aria-labelledby="editorial-related-title">
    <h2 id="editorial-related-title">По теме</h2>
    <ul>{[{ ...otherMaterial, important: linked?.important, title: linked?.title || otherMaterial.title }, RELATED_SEASON].map(entry => <li key={entry.href}>
      <Link to={entry.href}>
        <span>{entry.label}</span>
        <strong><ImportantNewsMark important={entry.important} />{entry.title}</strong>
        <ArrowRight size={16} aria-hidden="true" />
      </Link>
    </li>)}</ul>
  </section>;
}

function RecentNews({ slug }) {
  const [news, setNews] = useState([]);
  useEffect(() => {
    let active = true;
    publicApi.getNews({ limit: 12, sort: '-published_at', status: 'published' })
      .then(({ data }) => {
        if (!active) return;
        const published = item => Date.parse(item.published_at || item.created_at) || 0;
        const items = (data.items || []).filter(item => item.slug && item.slug !== slug && item.title);
        setNews(items.sort((first, second) => published(second) - published(first)).slice(0, 3));
      })
      .catch(() => {});
    return () => { active = false; };
  }, [slug]);

  return <aside className="hp-editorial-news" aria-labelledby="editorial-news-title">
    <h2 id="editorial-news-title">Другие новости</h2>
    {news.length > 0 && <ul>{news.map(item => <li key={item.slug}>
      <Link to={`/news/${item.slug}`}>
        <PublicationDate value={item.published_at || item.created_at} />
        <span><ImportantNewsMark important={item.important} />{item.title}</span>
      </Link>
    </li>)}</ul>}
    <Link className="hp-editorial-all-news" to="/news">Все новости <span aria-hidden="true">→</span></Link>
  </aside>;
}

function EditorialBlocks({ blocks, articleTables = false }) {
  return blocks.map(({ html, module }, index) => module
    ? <ModuleRenderer key={module.id || index} module={module} articleTables={articleTables} />
    : articleTables && /<table\b/iu.test(html || '') ? <ArticleTableHtml key={index} className="hp-editorial-copy" html={html} options={articleTables} />
      : <div className="hp-editorial-copy" key={index} dangerouslySetInnerHTML={{ __html: html }} />);
}

function EditorialModules({ blocks, isArticle, articleTables }) {
  if (blocks.length) return <div className="space-y-6"><EditorialBlocks blocks={blocks} articleTables={articleTables} /></div>;
  return isArticle ? null : <p>Содержимое отсутствует</p>;
}

function FinalResults({ results }) {
  if (!results.length) return null;
  return <section className="hp-editorial-results" id="results" aria-labelledby="results-title">
    <h2 id="results-title">Результаты финала</h2>
    <table aria-labelledby="results-title">
      <thead><tr><th scope="col">Место</th><th scope="col">Команда</th><th scope="col">Баллы</th></tr></thead>
      <tbody>{results.map(({ name, score, href }, index) => <tr key={index} data-winner={index === 0 ? '' : undefined}>
        <td>{index + 1}</td>
        <th scope="row">{href ? <a href={href}>{name}</a> : name}</th>
        <td>{score}</td>
      </tr>)}</tbody>
    </table>
  </section>;
}

export default function EditorialPage({ kind, material, modules, cover, showRating = false,
  allowLegacyContent = !material.modules?.length }) {
  const page = useRef(null);
  const article = useRef(null);
  const authorLink = useRef(null);
  const isArticle = kind === 'article';
  const preview = usePublicPreview();
  const articleTables = useMemo(() => isArticle && material.status === 'published' && !preview
    ? { title: material.title || 'Таблица', slug: material.slug } : false, [isArticle, material.status, material.title, material.slug, preview]);
  // These two articles have an approved editorial layout and a curated cross-link.
  const featured = material.slug === EDITORIAL_SLUGS[kind];
  const content = useMemo(() => {
    // An empty visible list can mean that configured modules were hidden.
    // Legacy text is only a source when the page has no module-based content.
    const source = allowLegacyContent ? material : { ...material, content: null };
    if (isArticle) return featured ? buildEditorialArticle(source, modules) : buildEditorialModules(source, modules, true);
    const news = buildEditorialNews(source, modules);
    return featured || news.results.length ? news : buildEditorialModules(source, modules, false);
  }, [featured, isArticle, material, modules, allowLegacyContent]);
  const author = material.author_name && /^https:\/\/[\w.-]+(?::\d+)?(?:[/?#]|$)/iu.test(material.author_url || '')
    ? { name: material.author_name, href: material.author_url, label: 'Страница автора' } : content.author;
  const hasResults = !isArticle && (featured || content.results?.length > 0);
  const hasToc = Boolean(content?.sections?.length);
  const sectionName = isArticle ? 'Статьи' : 'Новости';
  const sectionPath = isArticle ? '/articles' : '/news';
  const image = isPlaceholderMedia(cover) ? null : mediaUrl(cover);

  return <div ref={page} className={`hp-team-profile-page hp-editorial-page${articleTables ? ' hp-article-tables' : ''}`} data-kind={kind}>
    <div className="hp-editorial-intro">
      <nav className="hp-team-crumbs" aria-label="Хлебные крошки"><ol>
        <li><Link to="/">Главная</Link><span aria-hidden="true">›</span></li>
        <li><Link to={sectionPath}>{sectionName}</Link><span className="hp-editorial-last-divider" aria-hidden="true">›</span></li>
        <li aria-current="page">{material.title}</li>
      </ol></nav>
      <PilotTags tags={material.tags} />
    </div>
    <article ref={article} className="hp-editorial-layout hp-team-article" aria-labelledby="material-title"
      data-toc={hasToc}>
      <header className="hp-editorial-masthead">
        <TeamTitle title={material.title} id="material-title" prefix={!isArticle && <ImportantNewsMark important={material.important} />} />
        <div className="hp-editorial-meta">
          <PublicationDate value={material.published_at || material.created_at} />
          {author ? <a ref={authorLink} href="#material-author">{author.name}</a>
            : (material.author_name || material.author) && <span>{material.author_name || material.author}</span>}
        </div>
        {content?.lead ? <p className="hp-editorial-lead" dangerouslySetInnerHTML={{ __html: content.lead }} />
          : material.excerpt && (isArticle || !material.hide_duplicate_excerpt) && <p className="hp-editorial-lead">{material.excerpt}</p>}
        {image && <figure className="hp-editorial-cover">
          <img src={image} alt={cover.alt || material.title} fetchPriority="high"
            onError={({ currentTarget }) => { currentTarget.parentElement.hidden = true; }} />
          {cover.caption && <figcaption>{cover.caption}</figcaption>}
        </figure>}
      </header>
      {isArticle && <TeamProfileToc items={content?.sections ?? EMPTY_SECTIONS} article={article} page={page}
        linkedAnchor={authorLink} manageFragmentScroll />}
      <div className="hp-editorial-reading">
        <div className="hp-editorial-prose" id="material-content">
          {!featured && !hasResults ? <EditorialModules blocks={content.blocks} isArticle={isArticle} articleTables={articleTables} /> : isArticle ? <>
            <EditorialBlocks blocks={content.intro} articleTables={articleTables} />
            {content.sections.map(section => <section id={section.id} key={section.id} data-team-section aria-labelledby={`${section.id}-title`}>
              {section.alias && section.alias !== section.id && <span id={section.alias} className="hp-team-anchor" />}
              <h2 id={`${section.id}-title`}>{section.title}</h2>
              <EditorialBlocks blocks={section.blocks} articleTables={articleTables} />
            </section>)}
          </> : <>
            <FinalResults results={content.results} />
            <EditorialBlocks blocks={content.blocks} />
          </>}
        </div>
        {!isArticle && /^\/(?:news|kvn)\/[a-z0-9-]+(?:\/[a-z0-9-]+)?$/u.test(material.result_link?.href) &&
          <Link className="hp-news-outcome" to={material.result_link.href}>
            {material.result_link.title} <ArrowRight size={16} aria-hidden="true" />
          </Link>}
        <footer className="hp-editorial-end">
          {author && <div id="material-author" className="hp-editorial-author">
            <div><span>Автор</span><strong>{author.name}</strong></div>
            <a href={author.href} target="_blank" rel="noopener noreferrer">{author.label || 'Канал автора в Telegram'}</a>
          </div>}
          {content?.credit && <p className="hp-editorial-credit" dangerouslySetInnerHTML={{ __html: content.credit }} />}
          {content?.note && <p className="hp-editorial-note" dangerouslySetInnerHTML={{ __html: content.note }} />}
          <ForeignAgentNotice visible={material.foreign_agent_notice} notices={material.foreign_agent_notices} />
          {showRating && <RatingCard entityType="article" entityId={material._id || material.id} illustrated
            className="hp-editorial-rating" title="Оценить статью" />}
        </footer>
        {!isArticle && <NewsSources sources={material.sources} />}
        {featured && <EditorialRelated kind={kind} />}
        <RelatedArticles contentType={kind} contentId={material._id || material.id || material.slug} compact />
      </div>
      {!isArticle && <RecentNews slug={material.slug} />}
    </article>
  </div>;
}
