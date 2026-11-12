import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect, useRef } from 'react';
import { useSearchParams, Link } from 'react-router-dom';
import { ArrowRight, Check, Loader2, Search as SearchIcon, X } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import publicApi from '../utils/api';
import { usePageTitle } from '@/utils/pageTitle';
import { teamSubtitle, teamUrl } from '@/utils/teams';
import { useDesignPilot } from '../design-p4/DesignPilot';
import { PilotSearchIcon, PilotSearchMessage, PilotSearchPending, pilotSearchLabel } from '../design-p4/PilotSearch';

const contentTypeLabels = {
  person: 'Люди',
  team: 'Команды',
  show: 'Шоу',
  article: 'Статьи',
  news: 'Новости',
  wiki: 'Вики',
  section: 'Разделы',
  city: 'Города',
  quiz: 'Квизы'
};

const getItemPath = (item, type) => {
  if (type === 'section') return item.full_path;
  if (type === 'person') return `/people/${item.slug || item._id}`;
  if (type === 'team') return teamUrl(item) || `/kvn/teams/${item._id}`;
  if (type === 'show') return `/shows/${item.full_path || item.slug || item._id}`;
  if (type === 'city') return `/city/${item.slug || item._id}`;
  if (type === 'article') return `/articles/${item.slug || item._id}`;
  if (type === 'news') return `/news/${item.slug || item._id}`;
  if (type === 'quiz') return `/quizzes/${item.slug || item._id}`;
  return '#';
};

const getItemTitle = (item, type) => {
  if (type === 'person') return item.full_name || item.title;
  if (type === 'team' || type === 'show') return item.name || item.title;
  return item.title;
};

export default function SearchPage() {
  const { enabled: designPilot } = useDesignPilot();
  const [searchParams, setSearchParams] = useSearchParams();
  const query = searchParams.get('q') || '';
  const selectedType = searchParams.get('type') || '';
  
  const [results, setResults] = useState({});
  const [loading, setLoading] = useState(false);
  const [searchInput, setSearchInput] = useState(query);
  const [totalResults, setTotalResults] = useState(0);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const searchInputRef = useRef(null);

  usePageTitle(query ? `Поиск: ${query}` : 'Поиск');

  usePublicPageReady({loading, error: error});

  useEffect(() => {
    setSearchInput(query);
  }, [query]);

  useEffect(() => {
    setResults({});
    setTotalResults(0);
    setError(false);
    if (query.trim().length < 2) {
      setLoading(false);
      return undefined;
    }
    let active = true;
    setLoading(true);
    publicApi.search(query, { limit: 100, ...(selectedType ? { types: selectedType } : {}) })
      .then(({ data }) => {
        if (!active) return;
        setResults(data);
        setTotalResults(Object.values(data).reduce((total, items) => total + (Array.isArray(items) ? items.length : 0), 0));
      })
      .catch(() => { if (active) setError(true); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [query, selectedType, attempt]);

  const handleSearch = (e) => {
    e.preventDefault();
    if (searchInput.trim().length >= 2) {
      setSearchParams({ q: searchInput.trim(), ...(selectedType ? { type: selectedType } : {}) });
    }
  };

  const submittedQuery = query.trim();
  const queryInput = <Input ref={searchInputRef} type="search" aria-label="Поисковый запрос" placeholder="Введите поисковый запрос..."
    value={searchInput} onChange={event => setSearchInput(event.target.value)} className="min-w-0 flex-1" />;
  const searchForm = <form onSubmit={handleSearch} className={designPilot ? 'hp-p4-result-form' : 'flex gap-2'}>
    {designPilot ? <div className="hp-p4-result-field">
      <SearchIcon size={18} aria-hidden="true" />
      {queryInput}
      {(searchInput || query) && <button type="button" aria-label="Очистить запрос" onClick={() => {
        setSearchInput('');
        setSearchParams(selectedType ? { type: selectedType } : {});
        searchInputRef.current?.focus();
      }}><X size={18} aria-hidden="true" /></button>}
    </div> : queryInput}
    <Button type="submit">
      {!designPilot && <SearchIcon className="h-4 w-4 mr-2" aria-hidden="true" />}
      Найти
    </Button>
  </form>;

  return (
    <div className={`max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8${designPilot ? ' hp-p4-search-page' : ''}`}>
      {/* Search Header */}
      <div className={designPilot ? 'hp-p4-search-intro' : 'mb-8'}>
        {designPilot && searchForm}
        <div className={designPilot ? 'hp-p4-search-heading' : undefined}>
          <h1 className="text-3xl font-bold text-gray-900 mb-4">{designPilot && submittedQuery.length >= 2 ? 'Результаты поиска' : 'Поиск'}</h1>
          {designPilot && <Link className="hp-p4-editorial-link" to={results.team?.length ? `/teams?q=${encodeURIComponent(query)}` : '/teams'}>
            Каталог команд <ArrowRight size={16} aria-hidden="true" />
          </Link>}
        </div>
        {!designPilot && searchForm}
        {designPilot && totalResults > 0 && !loading && !error && <p className="hp-p4-search-count">Найдено результатов: <strong>{totalResults}</strong></p>}
        {query && <nav aria-label="Фильтр по типу контента" className="flex flex-wrap gap-2 mt-4">
          {[['', 'Все'], ...Object.entries(contentTypeLabels)].map(([type, label]) => (
            <button key={type} type="button" aria-pressed={selectedType === type}
              onClick={() => setSearchParams({ q: query, ...(type ? { type } : {}) })}
              className={`min-h-11 rounded-lg border px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-600 ${selectedType === type ? 'border-blue-600 bg-blue-50 text-blue-800' : 'text-gray-700 hover:bg-gray-100'}`}>
              {designPilot && selectedType === type && <Check size={16} aria-hidden="true" />}{label}
            </button>
          ))}
        </nav>}
      </div>

      {/* Loading */}
      {loading && (designPilot ? <PilotSearchPending /> :
        <div className="flex items-center justify-center gap-3 py-12" role="status">
          <Loader2 className="h-8 w-8 animate-spin text-blue-600" aria-hidden="true" />
        </div>
      )}

      {/* No query */}
      {!loading && !query && (designPilot ?
        <PilotSearchMessage title="Введите запрос для поиска">Введите не меньше двух символов.</PilotSearchMessage> :
        <div className="text-center py-12 text-gray-500">
          <SearchIcon className="h-12 w-12 mx-auto mb-4 text-gray-400" />
          <p>Введите запрос для поиска</p>
        </div>
      )}

      {/* Results */}
      {!loading && query && error && (designPilot ?
        <PilotSearchMessage title="Не удалось выполнить поиск" onRetry={() => setAttempt(value => value + 1)}>
          Проверьте соединение и попробуйте ещё раз.
        </PilotSearchMessage> :
        <div role="alert" className="text-center py-12 text-gray-600">
          <p>Не удалось выполнить поиск. Проверьте соединение и попробуйте ещё раз.</p>
          <Button variant="link" onClick={() => setAttempt(value => value + 1)}>Повторить поиск</Button>
        </div>
      )}

      {!loading && query && !error && (
        <div>
          {totalResults === 0 ? (designPilot ? <>
            {submittedQuery.length < 2 ? <PilotSearchMessage title="Введите запрос для поиска">Введите не меньше двух символов.</PilotSearchMessage> :
              <PilotSearchMessage title="Ничего не найдено">
                По запросу «{submittedQuery}» совпадений нет. Попробуйте другое слово или проверьте написание.
              </PilotSearchMessage>}
            {selectedType && submittedQuery.length >= 2 && <Button variant="link" onClick={() => setSearchParams({ q: query })}>Искать по всем типам</Button>}
          </> :
            <div className="text-center py-12 text-gray-500">
              <p>Ничего не найдено по запросу "{query}"</p>
              {selectedType && <Button variant="link" onClick={() => setSearchParams({ q: query })}>Искать по всем типам</Button>}
            </div>
          ) : (
            <div className="space-y-6">
              {!designPilot && <p className="text-sm text-gray-600">
                Найдено результатов: <strong>{totalResults}</strong>
              </p>}

              {designPilot ? <ul className="hp-p4-search-results">
                {Object.entries(results).flatMap(([type, items]) => Array.isArray(items) ? items.map(item => <li key={`${type}:${item._id}`}>
                  <Link to={getItemPath(item, type)}>
                    <PilotSearchIcon type={type} />
                    <span>
                      <small>{pilotSearchLabel(type, item)}</small>
                      <strong>{getItemTitle(item, type)}</strong>
                    </span>
                  </Link>
                </li>) : [])}
              </ul> : Object.entries(results).filter(([, items]) => Array.isArray(items) && items.length > 0).map(([type, items]) => (
                <Card key={type}>
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2">
                      {contentTypeLabels[type] || type}
                      <Badge variant="secondary">{items.length}</Badge>
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <div className="space-y-3">
                      {items.map((item) => (
                        <Link
                          key={item._id}
                          to={getItemPath(item, type)}
                          className="block p-3 rounded-lg border hover:bg-gray-50 transition-colors"
                        >
                          <h3 className="font-medium text-gray-900 mb-1">
                            {getItemTitle(item, type)}
                          </h3>
                          {type === 'team' && (
                            <p className="text-sm text-gray-500 mb-1">
                              {[teamSubtitle(item), item.facts?.['Город']].filter(Boolean).join(' · ')}
                            </p>
                          )}
                          {item.excerpt && (
                            <p className="text-sm text-gray-600 line-clamp-2">
                              {item.excerpt}
                            </p>
                          )}
                          {item.description && (
                            <p className="text-sm text-gray-600 line-clamp-2">
                              {item.description}
                            </p>
                          )}
                          {item.tags && item.tags.length > 0 && (
                            <div className="flex flex-wrap gap-1 mt-2">
                              {item.tags.slice(0, 3).map((tag) => (
                                <Badge key={tag} variant="outline" className="text-xs">
                                  {tag}
                                </Badge>
                              ))}
                            </div>
                          )}
                        </Link>
                      ))}
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
