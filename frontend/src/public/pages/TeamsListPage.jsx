import { usePublicPageReady } from '../utils/htmlPilot';
import { AdPreviewCatalogGrid } from '../components/AdLayoutPreview';
import { useState, useEffect } from 'react';
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Loader2, ChevronDown, ChevronLeft, ChevronRight, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import publicApi from '../utils/api';
import FittedImage from '@/components/FittedImage';
import { teamLogoUrl } from '@/utils/media';
import { teamUrl } from '@/utils/teams';
import AlphabetFilter from '../components/AlphabetFilter';
import CatalogFilters from '../components/CatalogFilters';
import { PilotCatalogSearch } from '../design-p4/PilotSearch';
import './TeamsCatalogPilot.css';
const categories = [{
  slug: 'kvn',
  title: 'Команды КВН',
  featured: true
}, {
  slug: 'zvezdy-ntv',
  title: 'Звёзды',
  featured: true
}, {
  slug: 'igra',
  title: 'ИГРА',
  retro: true
}, {
  slug: 'liga-gorodov',
  title: 'Лига Городов',
  retro: true
}, {
  slug: 'improv-teams',
  title: 'Импровизация. Команды',
  retro: true
}];
const sortOptions = [{
  value: 'alphabet',
  label: 'По алфавиту'
}];
const retroProjectOrder = ['liga-gorodov', 'igra', 'improv-teams'];
const pilotProjectLabel = category => category.slug === 'kvn' ? 'КВН' : category.title;
function PilotTeamCatalogCard({
  team,
  category
}) {
  const city = team.city || team.facts?.['Город'] || team.facts?.city;
  return <li>
    <Link to={teamUrl(team)} className="hp-p4-catalog-team hp-p4-catalog-card">
      <FittedImage src={teamLogoUrl(team)} fallbackKey={team} className="hp-p4-catalog-media" />
      <h2>{team.title}</h2>
      <p>{[pilotProjectLabel(category), city].filter(Boolean).join(' · ')}</p>
    </Link>
  </li>;
}
export default function TeamsListPage() {
  const navigate = useNavigate();
  const {
    category: categoryParam
  } = useParams();
  const category = categoryParam ? categories.find(item => item.slug === categoryParam) : categories[0];
  const categorySlug = category?.slug;
  const [searchParams, setSearchParams] = useSearchParams();
  const [teams, setTeams] = useState([]);
  const [total, setTotal] = useState(0);
  const [availableLetters, setAvailableLetters] = useState(null);
  const [filterOptions, setFilterOptions] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [search, setSearch] = useState(searchParams.get('q') || '');
  const query = searchParams.get('q') || '';
  const letter = searchParams.get('letter') || '';
  const city = searchParams.get('city') || '';
  const league = searchParams.get('league') || '';
  const year = searchParams.get('year') || '';
  const activeLeague = categorySlug === 'kvn' ? league : '';
  const activeYear = categorySlug === 'kvn' ? year : '';
  const sort = searchParams.get('sort') || 'popular';
  const page = Math.max(1, Number.parseInt(searchParams.get('page'), 10) || 1);
  const limit = 24;
  const [pilotFiltersOpen, setPilotFiltersOpen] = useState(Boolean(letter || city || activeLeague || activeYear || searchParams.has('sort')));
  usePublicPageReady({
    loading,
    error: error
  });
  useEffect(() => {
    if (!categorySlug) return undefined;
    let cancelled = false;
    setLoading(true);
    setError(false);
    publicApi.getTeamsByCategory(categorySlug, {
      skip: (page - 1) * limit,
      limit,
      search: query || undefined,
      letter: letter || undefined,
      city: city || undefined,
      league: activeLeague || undefined,
      year: activeYear || undefined,
      sort: sort === 'popular' ? 'popular' : undefined
    }).then(res => {
      if (cancelled) return;
      setTeams(res.data.items || []);
      setTotal(res.data.total || 0);
      setAvailableLetters(res.data.available_letters || null);
      setFilterOptions(res.data.filters || {});
    }).catch(() => {
      if (!cancelled) setError(true);
    }).finally(() => {
      if (!cancelled) setLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [categorySlug, page, query, letter, city, activeLeague, activeYear, sort]);
  useEffect(() => setSearch(query), [query]);
  useEffect(() => {
    if (letter || city || activeLeague || activeYear || sort !== 'popular') setPilotFiltersOpen(true);
  }, [letter, city, activeLeague, activeYear, sort]);
  const totalPages = Math.ceil(total / limit);
  const updateParam = (name, value) => {
    const params = new URLSearchParams(searchParams);
    if (value) params.set(name, value);else params.delete(name);
    params.delete('page');
    setSearchParams(params);
  };
  const categoryHref = slug => {
    const params = new URLSearchParams(searchParams);
    ['page', 'letter', 'league', 'year'].forEach(name => params.delete(name));
    const path = slug === 'kvn' ? '/teams' : `/teams/${slug}`;
    return `${path}${params.toString() ? `?${params}` : ''}`;
  };
  if (!category) return <Navigate to="/teams" replace />;
  const submitSearch = event => {
    event.preventDefault();
    updateParam('q', search.trim());
  };
  const updateSearch = value => {
    setSearch(value);
    if (!value && query) updateParam('q', '');
  };
  const activeFilters = [
    ['q', 'Поиск', query],
    ['letter', 'Буква', letter === 'other' ? 'Латиница, цифры и символы' : letter],
    ['city', 'Город', city],
    ['league', 'Лига', activeLeague && (filterOptions.leagues?.find(item => item.value === activeLeague)?.label || activeLeague)],
    ['year', 'Год участия', activeYear],
    ['sort', 'Порядок', sortOptions.find(item => item.value === sort)?.label]
  ].filter(([, , value]) => value);
  const filters = <>
    <CatalogFilters key={`${categorySlug}:${searchParams}`} searchParams={searchParams} setSearchParams={setSearchParams} fields={[{
      name: 'city',
      label: 'Город',
      type: 'text',
      placeholder: 'Например, Томск'
    }, ...(categorySlug === 'kvn' ? [{
      name: 'league',
      label: 'Лига',
      options: filterOptions.leagues || []
    }, {
      name: 'year',
      label: 'Год участия',
      options: filterOptions.years || []
    }] : []), {
      name: 'sort',
      label: 'Порядок',
      defaultLabel: 'По популярности',
      defaultValue: 'popular',
      options: sortOptions
    }]} />

    <div className="mb-8">
      <AlphabetFilter selectedLetter={letter} onLetterClick={nextLetter => updateParam('letter', nextLetter)} availableLetters={availableLetters} />
    </div>
  </>;
  return <div className={`max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8${' hp-p4-catalog'}`}>
      <nav className="mb-6" aria-label="Хлебные крошки">
        <ol className="flex items-center gap-2 text-sm text-gray-500">
          <li><Link to="/" className="hover:text-blue-600">Главная</Link></li>
          <li aria-hidden="true">{'›'}</li><li aria-current="page" className="text-gray-900">Команды</li>
        </ol>
      </nav>

      {<div className="hp-p4-teams-heading">
        <h1 id="p4-teams-heading">Команды</h1>
        <button type="button" className="hp-p4-teams-filter-toggle" aria-expanded={pilotFiltersOpen} aria-controls="p4-teams-advanced-filters" aria-label="Фильтры и сортировка" onClick={() => setPilotFiltersOpen(open => !open)}>
          <ChevronDown size={16} aria-hidden="true" /> Фильтры
        </button>
        <PilotCatalogSearch id="teams-search" query={search} onChange={updateSearch} onSubmit={submitSearch} placeholder="Поиск по названию команды" clearLabel="Очистить поиск по командам" submitLabel="Найти команду" />
        <nav aria-label="Проекты команд" className="hp-p4-projects">
          {categories.filter(item => item.featured).map(item => <Link key={item.slug} to={categoryHref(item.slug)} aria-current={category.slug === item.slug ? 'page' : undefined}>
            {pilotProjectLabel(item)}
          </Link>)}
          <select aria-label="Ретро-шоу" value={category.retro ? category.slug : ''} onChange={event => navigate(categoryHref(event.target.value))}>
            <option value="" disabled>Ретро-шоу</option>
            {retroProjectOrder.map(slug => <option key={slug} value={slug}>{categories.find(item => item.slug === slug).title}</option>)}
          </select>
        </nav>
      </div>}
      {<div id="p4-teams-advanced-filters" hidden={!pilotFiltersOpen}>
        {filters}
      </div>}
      {activeFilters.length > 0 && <div className="hp-team-active-filters" role="group" aria-label="Действующие фильтры">
        {activeFilters.map(([name, label, value]) => <button type="button" key={name}
          aria-label={`Снять фильтр «${label}» — ${value}`} data-filter={name} onClick={() => updateParam(name, '')}>
          <span>{label} · {value}</span><X size={15} aria-hidden="true" />
        </button>)}
      </div>}

      {loading ? <div className="flex items-center justify-center min-h-[40vh]" aria-label="Загрузка команд">
          <Loader2 className="h-8 w-8 animate-spin text-blue-600" />
        </div> : error ? <p role="alert" className="py-12 text-center text-gray-600">Не удалось загрузить команды. Обновите страницу и попробуйте ещё раз.</p> : teams.length === 0 ? <div className="text-center py-12 text-gray-600">
          <p>{query || letter || city || activeLeague || activeYear ? 'По этим условиям команды не найдены.' : 'В этом разделе пока нет команд.'}</p>
          {(query || letter || city || activeLeague || activeYear || sort !== 'popular') && <Button variant="link" onClick={() => setSearchParams({})}>Сбросить фильтры</Button>}
        </div> : <>
          <p className={'sr-only'} role={'status'}>{category.title}: {total}</p>
          {<AdPreviewCatalogGrid className="hp-p4-catalog-grid" aria-labelledby="p4-teams-heading">
            {teams.map(team => <PilotTeamCatalogCard key={team._id || team.id} team={team} category={category} />)}
          </AdPreviewCatalogGrid>}
          {totalPages > 1 && <div className="flex items-center justify-center gap-2 mt-8">
              <Button variant="outline" size="icon" aria-label="Предыдущая страница" disabled={page <= 1} onClick={() => {
          const params = new URLSearchParams(searchParams);
          params.set('page', String(page - 1));
          setSearchParams(params);
        }}><ChevronLeft className="h-4 w-4" /></Button>
              <span className="px-4 py-2 text-sm">Страница {page} из {totalPages}</span>
              <Button variant="outline" size="icon" aria-label="Следующая страница" disabled={page >= totalPages} onClick={() => {
          const params = new URLSearchParams(searchParams);
          params.set('page', String(page + 1));
          setSearchParams(params);
        }}><ChevronRight className="h-4 w-4" /></Button>
            </div>}
        </>}
    </div>;
}
