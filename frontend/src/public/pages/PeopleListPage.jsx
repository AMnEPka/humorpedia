import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Loader2, ChevronDown, ChevronLeft, ChevronRight } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import publicApi from '../utils/api';
import { personPhotoUrl } from '@/utils/media';
import FittedImage from '@/components/FittedImage';
import ListPageHeader from '../components/ListPageHeader';
import AlphabetFilter from '../components/AlphabetFilter';
import CatalogFilters from '../components/CatalogFilters';
import { useDesignPilot } from '../design-p4/DesignPilot';
import { PilotCatalogSearch } from '../design-p4/PilotSearch';
import './TeamsCatalogPilot.css';
import './PeopleCatalogPilot.css';

const sortOptions = [{ value: 'popular', label: 'По популярности' }];

export default function PeopleListPage() {
  const { enabled: designPilot } = useDesignPilot();
  const [searchParams, setSearchParams] = useSearchParams();
  const [people, setPeople] = useState([]);
  const [total, setTotal] = useState(0);
  const [availableLetters, setAvailableLetters] = useState(null);
  const [filterOptions, setFilterOptions] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [search, setSearch] = useState(searchParams.get('q') || '');
  const query = searchParams.get('q') || '';
  const letter = searchParams.get('letter') || '';
  const city = searchParams.get('city') || '';
  const role = designPilot ? '' : searchParams.get('role') || '';
  const team = searchParams.get('team') || '';
  const show = searchParams.get('show') || '';
  const sort = searchParams.get('sort') || '';
  const hasFilters = Boolean(letter || city || team || show || sort);
  const [filtersOpen, setFiltersOpen] = useState(hasFilters);
  const page = Math.max(1, Number.parseInt(searchParams.get('page'), 10) || 1);
  const limit = 24;

  usePublicPageReady({loading, error: error});

  useEffect(() => {
    let cancelled = false;
    const fetchPeople = async () => {
      setLoading(true);
      setError(false);
      try {
        const res = await publicApi.getPeople({ 
          skip: (page - 1) * limit,
          limit,
          search: query || undefined,
          letter: letter || undefined,
          city: city || undefined,
          role: role || undefined,
          team: team || undefined,
          show: show || undefined,
          sort: sort || undefined,
        });
        if (cancelled) return;
        setPeople(res.data.items || []);
        setTotal(res.data.total || 0);
        setFilterOptions(res.data.filters || {});
        if (Array.isArray(res.data.available_letters)) {
          setAvailableLetters(res.data.available_letters);
        }
      } catch (err) {
        if (!cancelled) setError(true);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    fetchPeople();
    return () => { cancelled = true; };
  }, [page, query, letter, city, role, team, show, sort]);

  useEffect(() => setSearch(query), [query]);
  useEffect(() => { if (hasFilters) setFiltersOpen(true); }, [hasFilters]);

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

  const alphabet = <AlphabetFilter selectedLetter={letter}
    onLetterClick={handleLetterClick} availableLetters={availableLetters} />;
  const filters = <CatalogFilters key={searchParams.toString()} searchParams={searchParams} setSearchParams={setSearchParams}
    fields={[
      { name: 'city', label: 'Город', options: filterOptions.cities || [] },
      ...(!designPilot ? [{ name: 'role', label: 'Роль / деятельность', options: filterOptions.roles || [] }] : []),
      { name: 'team', label: 'Команда', type: 'text', placeholder: 'Название команды' },
      { name: 'show', label: 'Шоу', options: filterOptions.shows || [] },
      { name: 'sort', label: 'Порядок', defaultLabel: 'По алфавиту', options: sortOptions },
    ]} />;

  return (
    <div className={`max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8${designPilot ? ' hp-p4-catalog hp-p4-people-catalog' : ''}`}>
      {/* Breadcrumb */}
      <nav className="mb-6" aria-label="Хлебные крошки">
        <ol className="flex items-center gap-2 text-sm text-gray-500">
          <li><Link to="/" className="hover:text-blue-600">Главная</Link></li>
          <li aria-hidden="true">{designPilot ? '›' : '/'}</li>
          <li aria-current="page" className="text-gray-900">Люди</li>
        </ol>
      </nav>

      {designPilot ? <>
        <header className="hp-p4-people-catalog-heading">
          <h1 id="p4-people-catalog-title">Люди</h1>
          <button type="button" className="hp-p4-people-catalog-filter-toggle" aria-expanded={filtersOpen}
            aria-controls="p4-people-filters" onClick={() => setFiltersOpen(open => !open)}>
            <ChevronDown size={16} aria-hidden="true" /> Фильтры
          </button>
          <PilotCatalogSearch id="people-search" query={search}
            onChange={updateSearch} onSubmit={handleSearch} placeholder="Поиск по имени человека"
            clearLabel="Очистить поиск по людям" submitLabel="Найти человека" />
        </header>
        <div id="p4-people-filters" hidden={!filtersOpen}>{alphabet}{filters}</div>
      </> : <>
        <ListPageHeader
          title="Люди"
          search={search}
          onSearchChange={setSearch}
          onSearch={handleSearch}
          placeholder="Поиск человека..."
          searchId="people-search"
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
        <p role="alert" className="py-12 text-center text-gray-600">Не удалось загрузить людей. Обновите страницу и попробуйте ещё раз.</p>
      ) : people.length === 0 ? (
        <div className="text-center py-12 text-gray-500">
          <p>{query || letter || city || role || team || show ? 'По этим условиям люди не найдены.' : 'В каталоге пока нет людей.'}</p>
        </div>
      ) : (
        <>
          {designPilot ? <ul className="hp-p4-catalog-grid" aria-labelledby="p4-people-catalog-title">
            {people.map(person => <li key={person.id || person._id || person.slug}>
              <Link to={`/people/${person.slug}`} className="hp-p4-catalog-card">
                <FittedImage src={personPhotoUrl(person)} fallbackKey={person} className="hp-p4-catalog-media" />
                <h2>{person.title}</h2>
              </Link>
            </li>)}
          </ul> : <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 gap-4">
            {people.map((person) => (
              <Link key={person.id} to={`/people/${person.slug}`}>
                <Card className="overflow-hidden hover:shadow-lg transition-shadow group">
                  <FittedImage
                    src={personPhotoUrl(person)}
                    fallbackKey={person}
                    alt=""
                    className="aspect-square"
                  />
                  <CardContent className="p-3">
                    <h3 className="font-medium text-sm text-gray-900 group-hover:text-blue-600 transition-colors line-clamp-2">
                      {person.title}
                    </h3>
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
