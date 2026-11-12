import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Loader2, ChevronDown, ChevronLeft, ChevronRight, Tv } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import publicApi from '../utils/api';
import { contentImageUrl } from '@/utils/media';
import FittedImage from '@/components/FittedImage';
import ListPageHeader from '../components/ListPageHeader';
import AlphabetFilter from '../components/AlphabetFilter';
import CatalogFilters from '../components/CatalogFilters';
import { useDesignPilot } from '../design-p4/DesignPilot';
import { PilotCatalogSearch } from '../design-p4/PilotSearch';
import './ShowsCatalogPilot.css';

const sortOptions = [{ value: 'popular', label: 'По популярности' }];

export default function ShowsListPage() {
  const { enabled: designPilot } = useDesignPilot();
  const [searchParams, setSearchParams] = useSearchParams();
  const [shows, setShows] = useState([]);
  const [total, setTotal] = useState(0);
  const [availableLetters, setAvailableLetters] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [search, setSearch] = useState(searchParams.get('q') || '');
  const query = searchParams.get('q') || '';
  const letter = searchParams.get('letter') || '';
  const sort = searchParams.get('sort') || '';
  const [filtersOpen, setFiltersOpen] = useState(Boolean(letter || sort));
  const page = Math.max(1, Number.parseInt(searchParams.get('page'), 10) || 1);
  const limit = 12;

  usePublicPageReady({loading, error: error});

  useEffect(() => {
    let cancelled = false;
    const fetchShows = async () => {
      setLoading(true);
      setError(false);
      try {
        const res = await publicApi.getShows({ 
          skip: (page - 1) * limit,
          limit,
          search: query || undefined,
          letter: letter || undefined,
          sort: sort || undefined,
        });
        if (cancelled) return;
        setShows(res.data.items || []);
        setTotal(res.data.total || 0);
        if (Array.isArray(res.data.available_letters)) {
          setAvailableLetters(res.data.available_letters);
        }
      } catch (err) {
        if (!cancelled) setError(true);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    fetchShows();
    return () => { cancelled = true; };
  }, [page, query, letter, sort]);

  useEffect(() => setSearch(query), [query]);
  useEffect(() => {
    if (letter || sort) setFiltersOpen(true);
  }, [letter, sort]);

  const totalPages = Math.ceil(total / limit);

  const applySearch = value => {
    const params = new URLSearchParams(searchParams);
    if (value) params.set('q', value);
    else params.delete('q');
    params.set('page', '1');
    setSearchParams(params);
  };

  const handleSearch = event => {
    event.preventDefault();
    applySearch(search.trim());
  };

  const updateSearch = value => {
    setSearch(value);
    if (!value && query) applySearch('');
  };

  const handleLetterClick = (nextLetter) => {
    const params = new URLSearchParams(searchParams);
    if (nextLetter) params.set('letter', nextLetter);
    else params.delete('letter');
    params.set('page', '1');
    setSearchParams(params);
  };

  const alphabet = <AlphabetFilter selectedLetter={letter} onLetterClick={handleLetterClick} availableLetters={availableLetters} />;
  const filters = <CatalogFilters key={searchParams.toString()} searchParams={searchParams} setSearchParams={setSearchParams}
    fields={[{ name: 'sort', label: 'Порядок', defaultLabel: 'По алфавиту', options: sortOptions }]} />;

  return (
    <div className={'max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8' + (designPilot ? ' hp-p4-catalog hp-p4-show-catalog' : '')}>
      {/* Breadcrumb */}
      <nav className="mb-6" aria-label="Хлебные крошки">
        <ol className="flex items-center gap-2 text-sm text-gray-500">
          <li><Link to="/" className="hover:text-blue-600">Главная</Link></li>
          <li aria-hidden="true">{designPilot ? '›' : '/'}</li>
          <li aria-current="page" className="text-gray-900">Шоу</li>
        </ol>
      </nav>

      {designPilot ? <>
        <header className="hp-p4-show-catalog-heading">
          <h1 id="p4-show-catalog-title">Шоу</h1>
          <button type="button" className="hp-p4-show-catalog-filter-toggle"
            aria-expanded={filtersOpen} aria-controls="p4-shows-filters" onClick={() => setFiltersOpen(open => !open)}>
            <ChevronDown size={16} aria-hidden="true" /> Фильтры
          </button>
          <PilotCatalogSearch id="shows-search" query={search} onChange={updateSearch} onSubmit={handleSearch}
            placeholder="Поиск по названию шоу" clearLabel="Очистить поиск по шоу" submitLabel="Найти шоу" />
        </header>
        <div id="p4-shows-filters" hidden={!filtersOpen}>
          {alphabet}
          {filters}
        </div>
      </> : <>
        <ListPageHeader
          title="Шоу и проекты"
          search={search}
          onSearchChange={setSearch}
          onSearch={handleSearch}
          placeholder="Поиск шоу..."
          searchId="shows-search"
        >
          {alphabet}
        </ListPageHeader>
        {filters}
      </>}

      {loading ? (
        <div className="flex items-center justify-center min-h-[40vh]">
          <Loader2 className="h-8 w-8 animate-spin text-blue-600" />
        </div>
      ) : error ? (
        <p role="alert" className="py-12 text-center text-gray-600">Не удалось загрузить шоу. Обновите страницу и попробуйте ещё раз.</p>
      ) : shows.length === 0 ? (
        <div className="text-center py-12 text-gray-500">
          <Tv className="h-12 w-12 mx-auto mb-4 opacity-50" />
          <p>{query || letter ? 'По этим условиям шоу не найдены.' : 'В каталоге пока нет шоу.'}</p>
        </div>
      ) : (
        <>
          {designPilot ? <ul className="hp-p4-catalog-grid" aria-labelledby="p4-show-catalog-title">
            {shows.map(show => <li key={show.id || show._id || show.slug}>
              <Link to={'/shows/' + (show.full_path || show.slug)} className="hp-p4-show-catalog-card">
                <FittedImage src={contentImageUrl(show, show.poster)} fallbackKey={show} className="hp-p4-catalog-media" />
                <h2>{show.title}</h2>
              </Link>
            </li>)}
          </ul> : <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-6">
            {shows.map((show) => (
              <Link key={show.id} to={`/shows/${show.full_path || show.slug}`}>
                <Card className="overflow-hidden hover:shadow-lg transition-shadow group h-full">
                  <FittedImage
                    src={contentImageUrl(show, show.poster)}
                    fallbackKey={show}
                    alt={show.title}
                    className="aspect-video"
                  />
                  <CardContent className="p-5">
                    <h3 className="font-semibold text-lg text-gray-900 group-hover:text-blue-600 transition-colors">
                      {show.title}
                    </h3>
                    {show.channel && (
                      <p className="text-sm text-gray-500 mt-1">{show.channel}</p>
                    )}
                    {show.excerpt && (
                      <p className="text-sm text-gray-600 mt-2 line-clamp-2">{show.excerpt}</p>
                    )}
                  </CardContent>
                </Card>
              </Link>
            ))}
          </div>}

          {/* Pagination */}
          {totalPages > 1 && (
            <div className="flex items-center justify-center gap-2 mt-8">
              <Button
                variant="outline"
                size="icon"
                aria-label="Предыдущая страница"
                disabled={page <= 1}
                onClick={() => {
                  const params = new URLSearchParams(searchParams);
                  params.set('page', String(page - 1));
                  setSearchParams(params);
                }}
              >
                <ChevronLeft className="h-4 w-4" />
              </Button>
              <span className="px-4 py-2 text-sm">
                Страница {page} из {totalPages}
              </span>
              <Button
                variant="outline"
                size="icon"
                aria-label="Следующая страница"
                disabled={page >= totalPages}
                onClick={() => {
                  const params = new URLSearchParams(searchParams);
                  params.set('page', String(page + 1));
                  setSearchParams(params);
                }}
              >
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
