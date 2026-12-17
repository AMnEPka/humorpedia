import ImportantNewsMark from './ImportantNewsMark';
import { useState, useEffect, useRef } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight, Menu, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';
import publicApi from '../utils/api';
import { readHomeBootstrap } from '../utils/homeBootstrap';
import { PilotLogo, ThemeControl } from '../design-p4/DesignPilot';
import { PilotSearchActions, PilotSearchIcon, PilotSearchMessage, PilotSearchPending, pilotSearchLabel } from '../design-p4/PilotSearch';
const staticNavigation = [{
  name: 'Новости',
  href: '/news'
}, {
  name: 'Статьи',
  href: '/articles'
}, {
  name: 'Люди',
  href: '/people'
}, {
  name: 'КВН',
  href: '/kvn'
}, {
  name: 'Команды',
  href: '/teams'
}, {
  name: 'Шоу',
  href: '/shows'
}, {
  name: 'География',
  href: '/city'
}, {
  name: 'Квизы',
  href: '/quizzes'
}, {
  name: 'Контакты',
  href: '/contacts'
}];
const pilotSearchExamples = [['Карим Курмангалиев', 'Екатерина Моргунова', 'Дмитрий Пермяков'], ['Регион-13', 'ЛУНа', 'Городъ Пятигорскъ'], ['Открытый микрофон', 'Чувство юмора', 'Теория']];
const pilotSearchPlaceholder = 'Поиск по humorpedia';
export default function Header() {
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [suggestions, setSuggestions] = useState([]);
  const [loadingSuggestions, setLoadingSuggestions] = useState(false);
  const [suggestionError, setSuggestionError] = useState(false);
  const [suggestionAttempt, setSuggestionAttempt] = useState(0);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [menuSections, setMenuSections] = useState(() => readHomeBootstrap(location.pathname + location.search)?.navigation || []);
  const [searchExample, setSearchExample] = useState('');
  const [searchFormFocused, setSearchFormFocused] = useState(false);
  const exampleGroup = useRef(null);
  const searchRef = useRef(null);
  const searchInputRef = useRef(null);
  const suggestionsRef = useRef(null);
  const navigate = useNavigate();
  useEffect(() => {
    if (location.pathname === '/' || searchFormFocused || searchQuery) { setSearchExample(''); return undefined; }
    const media = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    let timer;
    const resetExamples = () => {
      clearInterval(timer);
      setSearchExample('');
      if (document.hidden || media?.matches) return;
      timer = setInterval(() => {
        if (exampleGroup.current === null) {
          exampleGroup.current = Math.floor(Math.random() * pilotSearchExamples.length);
        }
        const examples = pilotSearchExamples[exampleGroup.current];
        setSearchExample(examples[Math.floor(Math.random() * examples.length)]);
        exampleGroup.current = (exampleGroup.current + 1) % pilotSearchExamples.length;
      }, 3600);
    };
    resetExamples();
    document.addEventListener('visibilitychange', resetExamples);
    media?.addEventListener?.('change', resetExamples);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', resetExamples);
      media?.removeEventListener?.('change', resetExamples);
    };
  }, [location.pathname, searchFormFocused, searchQuery]);
  useEffect(() => {
    const controller = new AbortController();
    let revision = 0;
    const refresh = async () => {
      const request = ++revision;
      try {
        const {
          data
        } = await publicApi.getSectionNavigation({
          signal: controller.signal
        });
        if (!controller.signal.aborted && request === revision) setMenuSections(data.items);
      } catch {
        // Keep the last loaded menu through a transient failure.
      }
    };
    refresh();
    window.addEventListener('focus', refresh);
    return () => {
      controller.abort();
      window.removeEventListener('focus', refresh);
    };
  }, [location.pathname]);
  useEffect(() => {
    // Load autocomplete suggestions
    const query = searchQuery.trim();
    if (query.length >= 2) {
      setLoadingSuggestions(true);
      setSuggestionError(false);
      setSuggestions([]);
      let cancelled = false;
      const timer = setTimeout(() => {
        publicApi.searchAutocomplete(query).then(res => {
          if (cancelled) {
            return;
          }
          setSuggestions(res.data);
        }).catch(err => {
          if (!cancelled) {
            console.error('Autocomplete error:', err);
            setSuggestions([]);
            setSuggestionError(true);
          }
        }).finally(() => {
          if (!cancelled) {
            setLoadingSuggestions(false);
          }
        });
      }, 300);
      return () => {
        cancelled = true;
        clearTimeout(timer);
      };
    } else {
      setSuggestions([]);
      setShowSuggestions(false);
      setLoadingSuggestions(false);
      setSuggestionError(false);
    }
  }, [searchQuery, suggestionAttempt]);
  useEffect(() => {
    // Close suggestions when clicking outside
    const handleClickOutside = e => {
      if (searchRef.current && !searchRef.current.contains(e.target)) {
        setShowSuggestions(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);
  const navigation = [...staticNavigation, ...menuSections];
  const activePath = navigation.reduce((active, {
    href
  }) => {
    const matches = location.pathname === href || location.pathname.startsWith(`${href}/`) || href === '/teams' && (location.pathname === '/kvn/teams' || location.pathname.startsWith('/kvn/teams/'));
    return matches && href.length > active.length ? href : active;
  }, '');
  const openSearchResults = () => {
    const query = searchQuery.trim();
    if (query.length < 2) {
      return;
    }
    setSearchQuery('');
    setShowSuggestions(false);
    navigate(`/search?q=${encodeURIComponent(query)}`);
  };
  const handleSearch = e => {
    e.preventDefault();
    openSearchResults();
  };
  const closeSearch = () => {
    setShowSuggestions(false);
    setSearchQuery('');
  };
  const handlePilotSearchKeys = event => {
    if (event.key === 'Escape' && showSuggestions) {
      event.preventDefault();
      searchInputRef.current?.focus();
      setShowSuggestions(false);
      return;
    }
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    if (!showSuggestions && event.target === searchInputRef.current && searchQuery.trim().length >= 2) {
      event.preventDefault();
      setShowSuggestions(true);
      return;
    }
    const links = [...(suggestionsRef.current?.querySelectorAll('a[href], .hp-p4-search-all') || [])];
    if (!links.length) return;
    const current = links.indexOf(event.target);
    if (current === -1 && event.target !== searchInputRef.current) return;
    event.preventDefault();
    const next = event.key === 'ArrowDown' ? current + 1 : (current === -1 ? links.length : current) - 1;
    (links[next] || searchInputRef.current)?.focus();
  };
  const exampleVisible = Boolean(searchExample && !searchFormFocused && !searchQuery);
  return <header className={cn('sticky top-0 z-50 bg-white border-b shadow-sm', 'hp-p4-header')}>
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className={cn('flex items-center justify-between h-16', 'hp-p4-header-row')}>
          {/* Logo */}
          <Link to="/" aria-label="Humorpedia — на главную" className="flex items-center gap-2">
            {<PilotLogo />}
          </Link>

          {/* Desktop Navigation */}
          <nav aria-label="Разделы сайта" className={`hp-p4-global-nav${mobileMenuOpen ? ' hp-p4-global-nav--open' : ''}`}>
            {navigation.map(item => <Link key={item.href} to={item.href} onClick={() => {
            setMobileMenuOpen(false);
          }} aria-current={activePath === item.href ? 'page' : undefined} className={cn('px-3 py-2 rounded-lg text-sm font-medium transition-colors', activePath === item.href ? 'bg-blue-50 text-blue-700' : 'text-gray-600 hover:text-gray-900 hover:bg-gray-100')}>
                {item.name}
              </Link>)}
          </nav>

          {/* Search & User Actions */}
          <div className={cn('flex items-center gap-2', 'hp-p4-header-actions')}>
            {/* Search */}
            <div className={cn('relative', 'hp-p4-header-search')} ref={searchRef} onBlur={event => {
            if (!event.currentTarget.contains(event.relatedTarget)) setShowSuggestions(false);
          }} onKeyDown={handlePilotSearchKeys}>
              {<div className="relative">
                  <form onSubmit={handleSearch} className={'hp-p4-search-form'} onFocus={() => setSearchFormFocused(true)} onBlur={event => {
                if (!event.currentTarget.contains(event.relatedTarget)) setSearchFormFocused(false);
              }}>
                    <div className={'hp-p4-search-input'}>
                      <Input ref={searchInputRef} type="search" aria-label="Поиск по энциклопедии" placeholder={location.pathname === '/' ? 'Поиск по энциклопедии' : pilotSearchPlaceholder} value={searchQuery} onChange={e => {
                    setSearchQuery(e.target.value);
                    setShowSuggestions(e.target.value.trim().length >= 2);
                  }} onFocus={() => {
                    setShowSuggestions(searchQuery.trim().length >= 2);
                  }} className="w-48 sm:w-64 pr-8" />
                      {exampleVisible && <span key={searchExample} className="hp-p4-search-example" aria-hidden="true">
                        Например, {searchExample}
                      </span>}
                    </div>

                    {<PilotSearchActions query={searchQuery} clearLabel="Очистить поиск по энциклопедии" submitLabel="Найти" onClear={() => {
                  setSearchQuery('');
                  searchInputRef.current?.focus();
                }} />}

                  </form>

                  {/* Autocomplete suggestions */}
                  {showSuggestions && searchQuery.trim().length >= 2 && <div ref={suggestionsRef} className={cn('absolute top-full mt-2 w-full sm:w-96 bg-white rounded-lg shadow-lg border z-50 max-h-96 overflow-y-auto', 'hp-p4-search-suggestions')} aria-live={undefined}>
                      {loadingSuggestions && <PilotSearchPending />}
                      {suggestionError && <PilotSearchMessage title="Не удалось загрузить подсказки" onRetry={() => {
                  searchInputRef.current?.focus();
                  setSuggestionAttempt(attempt => attempt + 1);
                }}>Проверьте соединение и попробуйте ещё раз.</PilotSearchMessage>}
                      {!suggestionError && !loadingSuggestions && suggestions.length === 0 && <p role={'status'} className="px-4 py-3 text-sm text-gray-600">Подсказок пока нет. Попробуйте полную выдачу.</p>}
                      {suggestions.length > 0 && <p role="status" className="sr-only">Найдено подсказок: {suggestions.length}</p>}
                      {suggestions.map(item => <Link key={`${item.source_type || item.type}:${item.id}`} to={item.path} onClick={event => {
                  if (!event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) closeSearch();
                }} className="hp-p4-search-suggestion">
                        <PilotSearchIcon type={item.type} />
                        <span>
                          <strong>{item.title}<ImportantNewsMark important={(item.source_type || item.type) === 'news' && item.important} /></strong>
                          <small>{pilotSearchLabel(item.type, item)}</small>
                          {item.type === 'content' && <span className="hp-p4-search-excerpt">{item.search_excerpt}</span>}
                        </span>
                      </Link>)}
                      <button type="button" onClick={openSearchResults} aria-label={`Показать все результаты по запросу «${searchQuery.trim()}»`} className={cn('w-full min-h-11 px-4 py-3 text-left text-sm font-medium text-blue-700 hover:bg-blue-50 border-t transition-colors', 'hp-p4-search-all')}>
                        {<>Все результаты <ArrowRight size={16} aria-hidden="true" /></>}
                      </button>
                    </div>}
                </div>}
            </div>
            {<ThemeControl />}
            {<Button type="button" variant="ghost" size="icon" aria-label={mobileMenuOpen ? 'Скрыть разделы сайта' : 'Открыть разделы сайта'} aria-expanded={mobileMenuOpen} className="hp-p4-mobile-menu min-w-11 min-h-11" onClick={() => setMobileMenuOpen(!mobileMenuOpen)}>{mobileMenuOpen ? <X size={21} /> : <Menu size={21} />}</Button>}

            {/* Mobile menu button */}

          </div>
        </div>

        {/* Mobile Navigation */}

      </div>
    </header>;
}
