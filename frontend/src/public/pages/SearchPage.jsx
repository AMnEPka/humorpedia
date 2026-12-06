import ImportantNewsMark from '../components/ImportantNewsMark';
import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect, useRef } from 'react';
import { useSearchParams, Link } from 'react-router-dom';
import { ArrowRight, Check, Search as SearchIcon, X } from 'lucide-react';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import publicApi from '../utils/api';
import { usePageTitle } from '@/utils/pageTitle';
import { contentTypeLabels, getItemPath, getItemTitle, searchFilterTypes } from '../utils/searchResult';
import { PilotSearchIcon, PilotSearchMessage, PilotSearchPending, pilotSearchLabel } from '../design-p4/PilotSearch';
import { CatalogPagination } from '../design-p4/PageFamily';

const PAGE_SIZE = 100;

export default function SearchPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const query = searchParams.get('q') || '';
  const typeParam = searchParams.get('type');
  const selectedType = searchFilterTypes.includes(typeParam) ? typeParam : '';
  const requestedPage = Number(searchParams.get('page'));
  const page = selectedType === 'content' && Number.isInteger(requestedPage) && requestedPage >= 1 && requestedPage <= 10000
    ? requestedPage : 1;
  const [results, setResults] = useState({});
  const [loading, setLoading] = useState(false);
  const [searchInput, setSearchInput] = useState(query);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const searchInputRef = useRef(null);
  const rows = Object.entries(results).flatMap(([type, items]) =>
    Array.isArray(items) ? items.map(item => ({ type, item })) : []
  ).sort((a, b) => (a.item.search_rank ?? Number.MAX_SAFE_INTEGER) - (b.item.search_rank ?? Number.MAX_SAFE_INTEGER)
    || Number(Boolean(a.item.search_excerpt)) - Number(Boolean(b.item.search_excerpt)));
  const visibleContent = results.content?.length || 0;
  const contentTotal = results.content_total ?? visibleContent;
  const totalResults = rows.length - visibleContent + contentTotal;
  const contentPages = Math.ceil(contentTotal / PAGE_SIZE);
  function contentPageParams(number) {
    const params = new URLSearchParams({q: query, type: 'content'});
    if (number > 1) params.set('page', String(number));
    return params;
  }
  usePageTitle(query ? `Поиск: ${query}` : 'Поиск');
  usePublicPageReady({
    loading,
    error: error
  });
  useEffect(() => {
    setSearchInput(query);
  }, [query]);
  useEffect(() => {
    setResults({});
    setError(false);
    if (query.trim().length < 2) {
      setLoading(false);
      return undefined;
    }
    let active = true;
    setLoading(true);
    publicApi.search(query, {
      limit: PAGE_SIZE,
      ...(!selectedType || selectedType === 'content' ? {include_content_total: true} : {}),
      ...(page > 1 ? {content_offset: (page - 1) * PAGE_SIZE} : {}),
      ...(selectedType ? {
        types: selectedType
      } : {})
    }).then(({
      data
    }) => {
      if (!active) return;
      setResults(data);
    }).catch(() => {
      if (active) setError(true);
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => {
      active = false;
    };
  }, [query, selectedType, page, attempt]);
  const handleSearch = e => {
    e.preventDefault();
    if (searchInput.trim().length >= 2) {
      setSearchParams({
        q: searchInput.trim(),
        ...(selectedType ? {
          type: selectedType
        } : {})
      });
    }
  };
  const submittedQuery = query.trim();
  const queryInput = <Input ref={searchInputRef} type="search" aria-label="Поисковый запрос" placeholder="Введите поисковый запрос..." value={searchInput} onChange={event => setSearchInput(event.target.value)} className="min-w-0 flex-1" />;
  const searchForm = <form onSubmit={handleSearch} className={'hp-p4-result-form'}>
    {<div className="hp-p4-result-field">
      <SearchIcon size={18} aria-hidden="true" />
      {queryInput}
      {(searchInput || query) && <button type="button" aria-label="Очистить запрос" onClick={() => {
        setSearchInput('');
        setSearchParams(selectedType ? {
          type: selectedType
        } : {});
        searchInputRef.current?.focus();
      }}><X size={18} aria-hidden="true" /></button>}
    </div>}
    <Button type="submit">

      Найти
    </Button>
  </form>;
  return <div className={`max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8${' hp-p4-search-page'}`}>
      {/* Search Header */}
      <div className={'hp-p4-search-intro'}>
        {searchForm}
        <div className={'hp-p4-search-heading'}>
          <h1 className="text-3xl font-bold text-gray-900 mb-4">{submittedQuery.length >= 2 ? 'Результаты поиска' : 'Поиск'}</h1>
          {<Link className="hp-p4-editorial-link" to={query ? `/teams?q=${encodeURIComponent(query)}` : '/teams'}>
            Каталог команд <ArrowRight size={16} aria-hidden="true" />
          </Link>}
        </div>

        {totalResults > 0 && !loading && !error && <p className="hp-p4-search-count">Найдено результатов: <strong>{totalResults}</strong></p>}
        {query && <nav aria-label="Фильтр по типу контента" className="flex flex-wrap gap-2 mt-4">
          {['', ...searchFilterTypes].map(type => <button key={type} type="button" aria-pressed={selectedType === type} onClick={() => setSearchParams({
          q: query,
          ...(type ? {
            type
          } : {})
        })} className={`min-h-11 rounded-lg border px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-600 ${selectedType === type ? 'border-blue-600 bg-blue-50 text-blue-800' : 'text-gray-700 hover:bg-gray-100'}`}>
              {selectedType === type && <Check size={16} aria-hidden="true" />}{contentTypeLabels[type] || 'Все'}
            </button>)}
        </nav>}
      </div>

      {/* Loading */}
      {loading && <PilotSearchPending />}

      {/* No query */}
      {!loading && !query && <PilotSearchMessage title="Введите запрос для поиска">Введите не меньше двух символов.</PilotSearchMessage>}

      {/* Results */}
      {!loading && query && error && <PilotSearchMessage title="Не удалось выполнить поиск" onRetry={() => setAttempt(value => value + 1)}>
          Проверьте соединение и попробуйте ещё раз.
        </PilotSearchMessage>}

      {!loading && query && !error && <div>
          {totalResults === 0 ? <>
            {submittedQuery.length < 2 ? <PilotSearchMessage title="Введите запрос для поиска">Введите не меньше двух символов.</PilotSearchMessage> : <PilotSearchMessage title="Ничего не найдено">
                По запросу «{submittedQuery}» совпадений нет. Попробуйте другое слово или проверьте написание.
              </PilotSearchMessage>}
            {selectedType && submittedQuery.length >= 2 && <Button variant="link" onClick={() => setSearchParams({
          q: query
        })}>Искать по всем типам</Button>}
          </> : rows.length === 0 ? <PilotSearchMessage title="На этой странице нет результатов">
            <Link to={{search: contentPageParams(1).toString()}}>К первой странице</Link>
          </PilotSearchMessage> : <div className="space-y-6">


              {<ul className="hp-p4-search-results">
                {rows.map(({ type, item }) => <li key={`${item.source_type || type}:${item._id}`}>
                  <Link to={getItemPath(item, item.source_type || type)}>
                    <PilotSearchIcon type={type} />
                    <span>
                      <small>{pilotSearchLabel(type, item)}</small>
                      <strong>{getItemTitle(item, item.source_type || type)}<ImportantNewsMark important={(item.source_type || type) === 'news' && item.important} /></strong>
                      {item.search_excerpt && <span className="hp-p4-search-excerpt">{item.search_excerpt}</span>}
                    </span>
                  </Link>
                </li>)}
              </ul>}
              {!selectedType && contentPages > 1 &&
                <Link className="hp-p4-editorial-link" to={{search: contentPageParams(2).toString()}}>
                  Ещё совпадения в содержимом <ArrowRight size={16} aria-hidden="true" />
                </Link>}
              {selectedType === 'content' && <CatalogPagination page={page} totalPages={contentPages}
                onPage={next => setSearchParams(contentPageParams(next))} />}
            </div>}
        </div>}
    </div>;
}
