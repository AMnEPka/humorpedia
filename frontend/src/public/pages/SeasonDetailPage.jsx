import { usePublicPageReady } from '../utils/htmlPilot';
import SeasonPilot from '../design-p4/SeasonPilot';
import { useState, useEffect, useMemo, useRef } from 'react';
import { useLocation, Link } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import publicApi from '../utils/api';
import { LeagueSeasonsNav } from '../components/LeagueSeasonsNav';
import { usePageTitle } from '@/utils/pageTitle';
import { teamStorage } from '../utils/teamStorage';
const EMPTY_SEASONS = [];
// Вспомогательная функция для извлечения города из facts
// Поддерживает поля "Город", "город", "Города", "города"
// Обрабатывает случаи, когда городов несколько (разделенных новой строкой или запятой)
// Удаляет HTML-теги (особенно <br>) из значения

export default function SeasonDetailPage({
  seasonData: initialSeasonData = null,
  seasonsNavCache = null
}) {
  const location = useLocation();
  const [seasonResult, setSeasonResult] = useState({ data: initialSeasonData, path: location.pathname });
  const season = seasonResult.data;
  const [loading, setLoading] = useState(!initialSeasonData);
  const [error, setError] = useState('');
  const [teamNames, setTeamNames] = useState({}); // Кэш полных названий команд по slug
  const localSeasonsNavCache = useRef(null);
  const navigationCache = seasonsNavCache || localSeasonsNavCache;
  const [leagueNavigation, setLeagueNavigation] = useState({ leagueSlug: '', items: [] });

  usePageTitle(season?.name || season?.title || (loading ? 'Сезон' : error ? 'Сезон не найден' : 'Сезон'));
  const seasonRoute = useMemo(() => {
    const parts = (location.pathname || '').split('/').filter(Boolean);
    // /kvn/<league>/<season>
    if (parts.length >= 3 && parts[0] === 'kvn') return { leagueSlug: parts[1], slug: parts[2] };
    return { leagueSlug: '', slug: '' };
  }, [location.pathname]);
  const navigationLeagueSlug = seasonRoute.leagueSlug;
  const leagueSeasons = leagueNavigation.leagueSlug === navigationLeagueSlug ? leagueNavigation.items : EMPTY_SEASONS;
  const computedPrevNext = useMemo(() => {
    const normalizePath = path => String(path || '').replace(/^\/+|\/+$/g, '');
    const currentFullPath = normalizePath(location.pathname);
    // При смене URL данные предыдущего сезона ещё могут оставаться в состоянии.
    const currentSeason = normalizePath(season?.full_path) === currentFullPath ? season : null;
    let index = leagueSeasons.findIndex(item => item.slug === seasonRoute.slug);
    if (index < 0) index = leagueSeasons.findIndex(item =>
      normalizePath(item.full_path) === currentFullPath || (currentSeason?.slug && item.slug === currentSeason.slug));
    return {
      prev: index > 0 ? leagueSeasons[index - 1] : null,
      next: index >= 0 && index < leagueSeasons.length - 1 ? leagueSeasons[index + 1] : null
    };
  }, [leagueSeasons, location.pathname, season, seasonRoute.slug]);
  usePublicPageReady({
    loading,
    error: error,
    contentPath: season?.full_path || seasonResult.path,
    serverRendered: Boolean(season?.season_data && !error)
  });
  useEffect(() => {
    // Если данные уже переданы через props - используем их
    if (initialSeasonData) {
      // Те же props на новом URL пока ещё относятся к предыдущему экрану.
      setSeasonResult(previous => previous.data === initialSeasonData ? previous : { data: initialSeasonData, path: location.pathname });
      setLoading(false);
      return;
    }

    // Иначе загружаем данные
    let cancelled = false;
    const fetchSeason = async () => {
      setLoading(true);
      setError('');
      try {
        const path = location.pathname;
        const cleanPath = path.startsWith('/') ? path.substring(1) : path;
        const res = await publicApi.getKvnByPath(cleanPath);
        if (cancelled) {
          return;
        }
        const data = res.data;

        // Проверяем наличие season_data
        if (!data.season_data) {
          setError('Сезон ещё не обработан. Используется старый формат.');
          return;
        }
        setSeasonResult({ data, path });
      } catch (err) {
        if (!cancelled) {
          console.error('Error fetching season:', err);
          setError('Сезон не найден');
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };
    fetchSeason();
    return () => {
      cancelled = true;
    };
  }, [location.pathname, initialSeasonData]);

  // Загружаем полные названия команд из локального хранилища и API
  useEffect(() => {
    if (!season?.season_data) return;
    const {
      winners = [],
      all_teams = []
    } = season.season_data;
    const slugs = new Set();

    // Собираем все slug
    winners.forEach(w => {
      const slug = typeof w === 'string' ? w : w.slug;
      if (slug) slugs.add(slug);
    });
    all_teams.forEach(t => {
      const slug = typeof t === 'string' ? t : t.slug;
      if (slug) slugs.add(slug);
    });
    const slugsArray = Array.from(slugs);

    // Сначала получаем из локального хранилища
    const stored = teamStorage.getTeams(slugsArray);

    // Если есть данные команд в ответе API, обновляем хранилище
    if (season.team_data && Object.keys(season.team_data).length > 0) {
      teamStorage.updateFromSeason(season.team_data, season.team_data_version);

      // Объединяем данные из хранилища и API (API имеет приоритет)
      const fromApi = season.team_data;
      setTeamNames({
        ...stored,
        ...fromApi
      });
    } else {
      // Используем только данные из хранилища
      setTeamNames(stored);
    }
  }, [season]);

  // Список общий для всех сезонов лиги; смена года только пересчитывает соседей.
  useEffect(() => {
    if (!navigationLeagueSlug) {
      navigationCache.current = null;
      setLeagueNavigation({ leagueSlug: '', items: [] });
      return;
    }
    let cancelled = false;
    let request = navigationCache.current;
    if (request?.leagueSlug !== navigationLeagueSlug) {
      request = {
        leagueSlug: navigationLeagueSlug,
        promise: publicApi.getKvnSeasonsNav(navigationLeagueSlug).then(res => res.data.items || [])
      };
      navigationCache.current = request;
    }
    request.promise.then(items => {
      if (!cancelled) setLeagueNavigation({ leagueSlug: navigationLeagueSlug, items });
    }).catch(() => {
      // Ошибка старого запроса не должна удалить уже загруженную другую лигу.
      if (navigationCache.current === request) navigationCache.current = null;
      if (!cancelled) setLeagueNavigation({
        leagueSlug: navigationLeagueSlug,
        items: []
      });
    });
    return () => {
      cancelled = true;
    };
  }, [navigationLeagueSlug, navigationCache]);
  if (loading) {
    return <div className="flex items-center justify-center min-h-[60vh]">
        <Loader2 className="h-8 w-8 animate-spin text-blue-600" />
      </div>;
  }
  if (error || !season?.season_data) {
    return <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12 text-center">
        <p className="text-gray-500 mb-4">{error || 'Сезон не найден'}</p>
        <Button asChild>
          <Link to="/">Вернуться на главную</Link>
        </Button>
      </div>;
  }
  const seasonData = season.season_data || {};
  const {
    stages = [],
    winners = [],
    all_teams = [],
    jury = [],
    editors = [],
    hosts = [],
    host = '',
    year = 0,
    league_slug: seasonLeagueSlug = '',
    intro_html = '',
    extra_sections = [],
    metadata = {}
  } = seasonData;
  const prevSeason = seasonData.prev_season;
  const nextSeason = seasonData.next_season;

  // Отладочная информация (можно убрать после проверки)
  if (process.env.NODE_ENV === 'development') {
    console.log('Season navigation debug:', {
      prevSeason,
      nextSeason,
      seasonLeagueSlug,
      full_path: season?.full_path,
      pathname: location.pathname
    });
  }

  // Приоритет 1: Извлекаем league_slug из текущего URL (самый надежный способ)
  // Формат URL: /kvn/vl-kvn/vl-2010 -> league_slug = "vl-kvn"
  let league_slug = '';
  if (location.pathname) {
    const pathParts = location.pathname.split('/').filter(Boolean);
    // Ищем структуру: kvn / league-slug / season-slug
    if (pathParts.length >= 3 && pathParts[0] === 'kvn') {
      league_slug = pathParts[1];
    } else if (pathParts.length >= 2 && pathParts[0] === 'kvn') {
      // Если только 2 части, возможно это лига без сезона
      league_slug = pathParts[1];
    }
  }

  // Приоритет 2: Если все еще нет league_slug, пытаемся извлечь из full_path сезона
  if (!league_slug && season?.full_path) {
    // Убираем начальный слэш, если есть
    const cleanPath = season.full_path.startsWith('/') ? season.full_path.substring(1) : season.full_path;
    const pathParts = cleanPath.split('/').filter(Boolean);
    if (pathParts.length >= 2 && pathParts[0] === 'kvn') {
      league_slug = pathParts[1];
    }
  }

  // Приоритет 3: Используем league_slug из seasonData только если не нашли выше
  if (!league_slug) {
    league_slug = seasonLeagueSlug;
  }

  // Функция для извлечения года из slug
  const extractYearFromSlug = slug => {
    if (!slug) return '';
    // Ищем 4-значное число в slug
    const match = slug.match(/\d{4}/);
    return match ? match[0] : slug;
  };

  // Извлекаем годы для отображения
  const effectivePrev = computedPrevNext.prev ? {
    year: String(computedPrevNext.prev.year || ''),
    to: computedPrevNext.prev.full_path ? `/${computedPrevNext.prev.full_path}` : `/kvn/${league_slug}/${computedPrevNext.prev.slug}`
  } : prevSeason ? {
    year: extractYearFromSlug(prevSeason),
    to: `/kvn/${league_slug}/${prevSeason}`
  } : null;
  const effectiveNext = computedPrevNext.next ? {
    year: String(computedPrevNext.next.year || ''),
    to: computedPrevNext.next.full_path ? `/${computedPrevNext.next.full_path}` : `/kvn/${league_slug}/${computedPrevNext.next.slug}`
  } : nextSeason ? {
    year: extractYearFromSlug(nextSeason),
    to: `/kvn/${league_slug}/${nextSeason}`
  } : null;

  // Ведущие - используем список hosts или одиночный host

  // Определяем название лиги
  const leagueNames = {
    'vl-kvn': 'Высшая лига КВН',
    'premier-liga': 'Премьер-лига КВН',
    '1l-kvn': 'Первая лига КВН',
    'ml-kvn': 'Международная лига КВН',
    'vul': 'Высшая украинская лига КВН'
  };
  const leagueName = leagueNames[league_slug] || league_slug;
  const leagueGenitive = {
    'vl-kvn': 'Высшей лиги КВН',
    'premier-liga': 'Премьер-лиги КВН',
    '1l-kvn': 'Первой лиги КВН',
    'ml-kvn': 'Международной лиги КВН',
    'vul': 'Высшей украинской лиги КВН'
  };
  const seasonsNav = leagueSeasons.length > 0 ? <LeagueSeasonsNav seasons={leagueSeasons} leagueSlug={league_slug} title={`Все сезоны ${leagueGenitive[league_slug] || leagueName}`} /> : null;
  return <SeasonPilot key={location.pathname} season={season} leagueName={leagueName} teamNames={teamNames} previous={effectivePrev} next={effectiveNext} seasonsNav={seasonsNav} />;
}
