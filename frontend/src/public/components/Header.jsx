import { useState, useEffect, useRef } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowRight, Search, Menu, X, Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';
import publicApi from '../utils/api';
import { PilotLogo, ThemeControl } from '../design-p4/DesignPilot';
import { PilotSearchIcon, PilotSearchMessage, PilotSearchPending, pilotSearchLabel } from '../design-p4/PilotSearch';

const staticNavigation = [
  { name: 'Новости', href: '/news' },
  { name: 'Статьи', href: '/articles' },
  { name: 'Люди', href: '/people' },
  { name: 'КВН', href: '/kvn' },
  { name: 'Команды', href: '/teams' },
  { name: 'Шоу', href: '/shows' },
  { name: 'География', href: '/city' },
  { name: 'Квизы', href: '/quizzes' },
  { name: 'Контакты', href: '/contacts' },
];

const contentTypeLabels = {
  person: 'Персона',
  team: 'Команда',
  show: 'Шоу',
  article: 'Статья',
  news: 'Новость',
  section: 'Раздел',
  city: 'Город',
  quiz: 'Квиз',
};

const pilotSearchExamples = ['Чувство юмора', 'Союз', 'Александр Гудков', 'Звёзды на НТВ', 'Камызяки'];
const pilotSearchPlaceholder = 'Поиск по humorpedia';

export default function Header({ designPilot = false }) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [suggestions, setSuggestions] = useState([]);
  const [loadingSuggestions, setLoadingSuggestions] = useState(false);
  const [suggestionError, setSuggestionError] = useState(false);
  const [suggestionAttempt, setSuggestionAttempt] = useState(0);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [menuSections, setMenuSections] = useState([]);
  const [exampleIndex, setExampleIndex] = useState(0);
  const [searchFocused, setSearchFocused] = useState(false);
  const [animateExamples, setAnimateExamples] = useState(false);
  const searchRef = useRef(null);
  const searchInputRef = useRef(null);
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    if (searchOpen) searchInputRef.current?.focus();
  }, [searchOpen]);

  useEffect(() => {
    if (!designPilot) return undefined;
    const media = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    const update = () => setAnimateExamples(!media?.matches);
    update();
    media?.addEventListener?.('change', update);
    return () => media?.removeEventListener?.('change', update);
  }, [designPilot]);

  useEffect(() => {
    if (!animateExamples || searchFocused || searchQuery) return undefined;
    const timer = setInterval(() => setExampleIndex(index => (index + 1) % pilotSearchExamples.length), 3600);
    return () => clearInterval(timer);
  }, [animateExamples, searchFocused, searchQuery]);

  useEffect(() => {
    let cancelled = false;
    // Load sections that should appear in main menu
    publicApi.getSections({ in_main_menu: true, status: 'published' })
      .then(res => {
        if (cancelled) {
          return;
        }
        const sections = res.data.items || [];
        const sectionLinks = sections.map(s => ({
          name: s.menu_title || s.title,
          href: s.full_path,
          order: s.order || 0
        }));
        console.log('Loaded menu sections:', sectionLinks);
        setMenuSections(sectionLinks.sort((a, b) => a.order - b.order));
      })
      .catch(err => {
        if (!cancelled) {
          console.error('Error loading menu sections:', err);
          setMenuSections([]);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    // Load autocomplete suggestions
    const query = searchQuery.trim();
    if (query.length >= 2) {
      setLoadingSuggestions(true);
      setSuggestionError(false);
      if (designPilot) setSuggestions([]);
      let cancelled = false;
      const timer = setTimeout(() => {
        publicApi.searchAutocomplete(query)
          .then(res => {
            if (cancelled) {
              return;
            }
            setSuggestions(res.data);
            if (!designPilot) setShowSuggestions(true);
          })
          .catch(err => {
            if (!cancelled) {
              console.error('Autocomplete error:', err);
              setSuggestions([]);
              setSuggestionError(true);
              if (!designPilot) setShowSuggestions(true);
            }
          })
          .finally(() => {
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
  }, [searchQuery, designPilot, suggestionAttempt]);

  useEffect(() => {
    // Close suggestions when clicking outside
    const handleClickOutside = (e) => {
      if (searchRef.current && !searchRef.current.contains(e.target)) {
        setShowSuggestions(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const navigation = designPilot ? staticNavigation : [...menuSections, ...staticNavigation];

  const openSearchResults = () => {
    const query = searchQuery.trim();
    if (query.length < 2) {
      return;
    }
    setSearchQuery('');
    setSearchOpen(false);
    setShowSuggestions(false);
    navigate(`/search?q=${encodeURIComponent(query)}`);
  };

  const handleSearch = (e) => {
    e.preventDefault();
    openSearchResults();
  };

  const closeSearch = () => {
    setSearchOpen(false);
    setShowSuggestions(false);
    setSearchQuery('');
  };

  const handleSuggestionClick = (suggestion) => {
    closeSearch();
    navigate(suggestion.path);
  };

  return (
    <header className={cn('sticky top-0 z-50 bg-white border-b shadow-sm', designPilot && 'hp-p4-header')}>
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className={cn('flex items-center justify-between h-16', designPilot && 'hp-p4-header-row')}>
          {/* Logo */}
          <Link to="/" aria-label="Humorpedia — на главную" className="flex items-center gap-2">
            {designPilot ? <PilotLogo /> : <><div className="w-10 h-10 bg-gradient-to-br from-blue-600 to-blue-800 rounded-lg flex items-center justify-center">
              <span className="text-white font-bold text-xl">H</span>
            </div>
            <span className="text-xl font-bold text-gray-900 hidden sm:block">Humorpedia</span></>}
          </Link>

          {/* Desktop Navigation */}
          <nav aria-label="Разделы сайта" className={designPilot ? `hp-p4-global-nav${mobileMenuOpen ? ' hp-p4-global-nav--open' : ''}` : 'hidden lg:flex items-center gap-1'}>
            {navigation.map((item) => (
              <Link
                key={item.name}
                to={item.href}
                onClick={() => { if (designPilot) setMobileMenuOpen(false); }}
                aria-current={(location.pathname.startsWith(item.href) || (item.href === '/teams' && location.pathname === '/kvn/teams')) ? 'page' : undefined}
                className={cn(
                  'px-3 py-2 rounded-lg text-sm font-medium transition-colors',
                  (location.pathname.startsWith(item.href) || (item.href === '/teams' && location.pathname === '/kvn/teams'))
                    ? 'bg-blue-50 text-blue-700'
                    : 'text-gray-600 hover:text-gray-900 hover:bg-gray-100'
                )}
              >
                {item.name}
              </Link>
            ))}
          </nav>

          {/* Search & User Actions */}
          <div className={cn('flex items-center gap-2', designPilot && 'hp-p4-header-actions')}>
            {/* Search */}
            <div className={cn('relative', designPilot && 'hp-p4-header-search')} ref={searchRef} onBlur={designPilot ? event => {
              if (!event.currentTarget.contains(event.relatedTarget)) setShowSuggestions(false);
            } : undefined} onKeyDown={designPilot ? event => {
              if (event.key !== 'Escape' || !showSuggestions) return;
              event.preventDefault();
              searchInputRef.current?.focus();
              setShowSuggestions(false);
            } : undefined}>
              {searchOpen || designPilot ? (
                <div className={cn('relative', designPilot && 'hp-p4-search-panel')}>
                  <form onSubmit={handleSearch} className="flex items-center">
                    <Input
                      ref={searchInputRef}
                      type="search"
                      aria-label="Поиск по энциклопедии"
                      placeholder={designPilot ? animateExamples && !searchFocused ? `Например, ${pilotSearchExamples[exampleIndex]}` : pilotSearchPlaceholder : 'Поиск...'}
                      value={searchQuery}
                      onChange={e => {
                        setSearchQuery(e.target.value);
                        if (designPilot) setShowSuggestions(e.target.value.trim().length >= 2);
                      }}
                      onFocus={designPilot ? () => {
                        setSearchFocused(true);
                        setShowSuggestions(searchQuery.trim().length >= 2);
                      } : undefined}
                      onBlur={designPilot ? () => setSearchFocused(false) : undefined}
                      className="w-48 sm:w-64 pr-8"
                      autoFocus={searchOpen}
                      onKeyDown={event => {
                        if (!designPilot && event.key === 'Escape') {
                          setSearchOpen(false);
                          setShowSuggestions(false);
                        }
                      }}
                    />
                    {loadingSuggestions && !designPilot && (
                      <Loader2 className="absolute right-10 top-1/2 -translate-y-1/2 h-4 w-4 animate-spin text-gray-400" />
                    )}
                    {designPilot && searchQuery && <button type="button" className="hp-p4-search-clear" aria-label="Очистить поиск по энциклопедии" onClick={() => {
                      setSearchQuery('');
                      searchInputRef.current?.focus();
                    }}><X size={18} aria-hidden="true" /></button>}
                    {designPilot && <button type="submit" className="hp-p4-search-submit" aria-label="Найти"><img src="/design-p4/search-mark.svg" alt="" width="21" height="24" /></button>}
                    {!designPilot && <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label="Закрыть поиск"
                      onClick={() => {
                        setSearchOpen(false);
                        setShowSuggestions(false);
                        setSearchQuery('');
                      }}
                      className="ml-1 min-w-11 min-h-11"
                    >
                      <X className="h-5 w-5" />
                    </Button>}
                  </form>
                  
                  {/* Autocomplete suggestions */}
                  {showSuggestions && searchQuery.trim().length >= 2 && (
                    <div className={cn('absolute top-full mt-2 w-full sm:w-96 bg-white rounded-lg shadow-lg border z-50 max-h-96 overflow-y-auto', designPilot && 'hp-p4-search-suggestions')} aria-live={designPilot ? undefined : 'polite'}>
                      {designPilot && loadingSuggestions && <PilotSearchPending />}
                      {suggestionError && (designPilot ? <PilotSearchMessage title="Не удалось загрузить подсказки" onRetry={() => {
                        searchInputRef.current?.focus();
                        setSuggestionAttempt(attempt => attempt + 1);
                      }}>Проверьте соединение и попробуйте ещё раз.</PilotSearchMessage> :
                        <p role="alert" className="px-4 py-3 text-sm text-red-700">Не удалось загрузить подсказки. Откройте полную выдачу.</p>)}
                      {!suggestionError && !loadingSuggestions && suggestions.length === 0 && (
                        <p role={designPilot ? 'status' : undefined} className="px-4 py-3 text-sm text-gray-600">Подсказок пока нет. Попробуйте полную выдачу.</p>
                      )}
                      {designPilot && suggestions.length > 0 && <p role="status" className="sr-only">Найдено подсказок: {suggestions.length}</p>}
                      {designPilot ? suggestions.map(item => <Link key={`${item.type}:${item.id}`} to={item.path} onClick={event => {
                        if (!event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) closeSearch();
                      }} className="hp-p4-search-suggestion">
                        <PilotSearchIcon type={item.type} />
                        <span><strong>{item.title}</strong><small>{pilotSearchLabel(item.type, item)}</small></span>
                      </Link>) : suggestions.map((item) => (
                        <button type="button"
                          key={`${item.type}:${item.id}`}
                          onClick={() => handleSuggestionClick(item)}
                          className="w-full min-h-11 text-left px-4 py-3 hover:bg-gray-50 border-b last:border-b-0 transition-colors"
                        >
                          <div className="flex items-start gap-3">
                            {item.image && <img src={item.image} alt="" className="h-12 w-12 rounded object-cover flex-shrink-0" />}
                            <div className="flex-1 min-w-0">
                              <p className="font-medium text-gray-900 truncate">
                                {item.title}
                              </p>
                              <p className="text-xs text-gray-500 mt-1">
                                {contentTypeLabels[item.type] || item.type}
                                {item.context && ` · ${item.context}`}
                              </p>
                            </div>
                          </div>
                        </button>
                      ))}
                      <button
                        type="button"
                        onClick={openSearchResults}
                        aria-label={designPilot ? `Показать все результаты по запросу «${searchQuery.trim()}»` : undefined}
                        className={cn('w-full min-h-11 px-4 py-3 text-left text-sm font-medium text-blue-700 hover:bg-blue-50 border-t transition-colors', designPilot && 'hp-p4-search-all')}
                      >
                        {designPilot ? <>Все результаты <ArrowRight size={16} aria-hidden="true" /></> : `Показать все результаты по запросу «${searchQuery.trim()}»`}
                      </button>
                    </div>
                  )}
                </div>
              ) : (
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Открыть поиск"
                  onClick={() => setSearchOpen(true)}
                  className="text-gray-600 min-w-11 min-h-11"
                >
                  <Search className="h-5 w-5" />
                </Button>
              )}
            </div>
            {designPilot && <ThemeControl />}
            {designPilot && <Button type="button" variant="ghost" size="icon" aria-label={mobileMenuOpen ? 'Скрыть разделы сайта' : 'Открыть разделы сайта'} aria-expanded={mobileMenuOpen} className="hp-p4-mobile-menu min-w-11 min-h-11" onClick={() => setMobileMenuOpen(!mobileMenuOpen)}>{mobileMenuOpen ? <X size={21} /> : <Menu size={21} />}</Button>}

            {/* Mobile menu button */}
            {!designPilot && <Button
              variant="ghost"
              size="icon"
              aria-label={mobileMenuOpen ? 'Закрыть меню' : 'Открыть меню'}
              aria-expanded={mobileMenuOpen}
              className="lg:hidden text-gray-600 min-w-11 min-h-11"
              onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            >
              {mobileMenuOpen ? <X className="h-6 w-6" /> : <Menu className="h-6 w-6" />}
            </Button>}
          </div>
        </div>

        {/* Mobile Navigation */}
        {mobileMenuOpen && !designPilot && (
          <div className="lg:hidden py-4 border-t">
            <nav className="flex flex-col gap-1">
              {navigation.map((item) => (
                <Link
                  key={item.name}
                  to={item.href}
                  onClick={() => setMobileMenuOpen(false)}
                  className={cn(
                    'min-h-11 flex items-center px-3 py-2 rounded-lg text-sm font-medium transition-colors',
                    (location.pathname.startsWith(item.href) || (item.href === '/teams' && location.pathname === '/kvn/teams'))
                      ? 'bg-blue-50 text-blue-700'
                      : 'text-gray-600 hover:text-gray-900 hover:bg-gray-100'
                  )}
                >
                  {item.name}
                </Link>
              ))}
            </nav>
          </div>
        )}
      </div>
    </header>
  );
}
