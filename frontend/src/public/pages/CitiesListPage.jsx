import { usePublicPageReady } from '../utils/htmlPilot';
import { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import publicApi from '../utils/api';
import { contentImageUrl } from '@/utils/media';
import ListPageHeader from '../components/ListPageHeader';
import AlphabetFilter from '../components/AlphabetFilter';
import { PilotCatalogSearch } from '../design-p4/PilotSearch';
import { CatalogCoverCard, CatalogPagination, PageBreadcrumbs } from '../design-p4/PageFamily';
const cityRating = city => typeof city.rating === 'object' ? city.rating?.average : city.rating;
export default function CitiesListPage() {
  const [cities, setCities] = useState([]);
  const [total, setTotal] = useState(0);
  const [availableLetters, setAvailableLetters] = useState(null);
  const [loading, setLoading] = useState(true);
  const [metadataError, setMetadataError] = useState(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const page = Math.max(1, Number.parseInt(searchParams.get('page'), 10) || 1);
  const query = searchParams.get('q') || searchParams.get('search') || '';
  const letter = searchParams.get('letter') || '';
  const [search, setSearch] = useState(query);
  const limit = 24;
  usePublicPageReady({
    loading,
    error: metadataError
  });
  useEffect(() => {
    const fetchCities = async () => {
      setLoading(true);
      setMetadataError(null);
      try {
        const params = {
          skip: (page - 1) * limit,
          limit,
          status: 'published',
          ...(query && {
            search: query
          }),
          ...(letter && {
            letter
          })
        };
        const response = await publicApi.getCities(params);
        setCities(response.data.items || []);
        setTotal(response.data.total || 0);
        if (Array.isArray(response.data.available_letters)) {
          setAvailableLetters(response.data.available_letters);
        }
      } catch (error) {
        setMetadataError(error);
        console.error('Error fetching cities:', error);
      } finally {
        setLoading(false);
      }
    };
    fetchCities();
  }, [page, query, letter]);
  useEffect(() => setSearch(query), [query]);
  const applySearch = value => {
    const params = new URLSearchParams(searchParams);
    params.delete('search');
    if (value.trim()) params.set('q', value.trim());else params.delete('q');
    params.set('page', '1');
    setSearchParams(params);
  };
  const handleSearch = event => {
    event.preventDefault();
    applySearch(search);
  };
  const updatePilotSearch = value => {
    setSearch(value);
    if (!value && query) applySearch('');
  };
  const handleLetterClick = nextLetter => {
    const params = new URLSearchParams(searchParams);
    if (nextLetter) params.set('letter', nextLetter);else params.delete('letter');
    params.set('page', '1');
    setSearchParams(params);
  };
  const totalPages = Math.ceil(total / limit);
  const onPage = nextPage => {
    const params = new URLSearchParams(searchParams);
    params.set('page', String(nextPage));
    setSearchParams(params);
  };
  const alphabet = <AlphabetFilter selectedLetter={letter} onLetterClick={handleLetterClick} availableLetters={availableLetters} />;
  return <div className="hp-family-page">
    <PageBreadcrumbs current="География" />
    <ListPageHeader title="География" searchControl={<PilotCatalogSearch id="cities-search" query={search} onChange={updatePilotSearch} onSubmit={handleSearch} placeholder="Поиск города" clearLabel="Очистить поиск города" submitLabel="Найти город" />}>
      {alphabet}
    </ListPageHeader>
    {loading ? <p className="hp-family-note" role="status">Загружаем города…</p> : metadataError ? <p className="hp-family-note" role="alert">Не удалось загрузить города. Обновите страницу.</p> : !cities.length ? <p className="hp-family-note">Города не найдены</p> : <>
            <p className="mb-4" role="status">Найдено городов: {total}</p>
            <ul className="hp-family-grid">
              {cities.map(city => {
          const rating = cityRating(city);
          return <CatalogCoverCard key={city._id || city.id || city.slug} title={city.name || city.title} to={`/city/${city.slug}`} image={contentImageUrl(city, city.poster)} item={city}>
                  {city.description && <p>{city.description}</p>}
                  {typeof rating === 'number' && rating > 0 && <p>Оценка: {rating.toFixed(1)}</p>}
                </CatalogCoverCard>;
        })}
            </ul>
            <CatalogPagination page={page} totalPages={totalPages} onPage={onPage} />
          </>}
  </div>;
}
