import { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Moon, Sun } from 'lucide-react';
import { DESIGN_SESSION_KEY, THEME_STORAGE_KEY, browserStorage, designChoice, readStorage, validTheme, writeStorage } from './pilotPreferences';
import PageToc from './PageToc';
import './DesignPilot.css';

const noop = () => {};
const PilotContext = createContext({ enabled: false, theme: 'light', themeChoice: 'system', setThemeChoice: noop, registerToc: noop, railTarget: null, setRailTarget: noop });
export const useDesignPilot = () => useContext(PilotContext);

export function DesignPilotProvider({ children, defaultEnabled = false }) {
  const location = useLocation();
  const pageKey = location.pathname + location.search;
  // Release pages follow the URL on both server and client. A past preview session cannot override them.
  const storedDesign = defaultEnabled ? null : readStorage(browserStorage('sessionStorage'), DESIGN_SESSION_KEY);
  const enabled = designChoice(location.search, storedDesign, defaultEnabled);
  const [themeChoice, setChoice] = useState(() => validTheme(readStorage(browserStorage('localStorage'), THEME_STORAGE_KEY)));
  const [systemDark, setSystemDark] = useState(() => window.matchMedia?.('(prefers-color-scheme: dark)').matches || false);
  const [toc, setToc] = useState({ items: [], pageKey: '' });
  const [railTarget, setRailTarget] = useState(null);

  useEffect(() => {
    if (defaultEnabled) return;
    const requested = new URLSearchParams(location.search).get('design');
    if (requested === 'p4') writeStorage(browserStorage('sessionStorage'), DESIGN_SESSION_KEY, 'p4');
    if (requested === 'off' || requested === 'classic') {
      writeStorage(browserStorage('sessionStorage'), DESIGN_SESSION_KEY, null);
    }
  }, [location.search, defaultEnabled]);

  useEffect(() => {
    const media = window.matchMedia?.('(prefers-color-scheme: dark)');
    if (!media) return undefined;
    const update = event => setSystemDark(event.matches);
    if (media.addEventListener) media.addEventListener('change', update);
    else media.addListener?.(update);
    return () => {
      if (media.removeEventListener) media.removeEventListener('change', update);
      else media.removeListener?.(update);
    };
  }, []);

  const value = useMemo(() => ({
    enabled,
    theme: themeChoice === 'system' ? (systemDark ? 'dark' : 'light') : themeChoice,
    themeChoice,
    setThemeChoice: choice => {
      const next = validTheme(choice);
      setChoice(next);
      writeStorage(browserStorage('localStorage'), THEME_STORAGE_KEY, next);
    },
    pageKey,
    toc: toc.pageKey === pageKey && !/^\/(?:$|news(?:\/|$)|quizzes(?:\/|$))/.test(location.pathname) ? toc.items : [],
    registerToc: setToc,
    railTarget,
    setRailTarget,
  }), [enabled, themeChoice, systemDark, pageKey, toc, location.pathname, railTarget]);

  return <PilotContext.Provider value={value}>{children}</PilotContext.Provider>;
}

export function usePageToc(items, { disabled = false } = {}) {
  const { enabled, pageKey, registerToc } = useDesignPilot();
  useEffect(() => {
    if (!enabled || disabled) return undefined;
    registerToc({ items, pageKey });
    return () => registerToc(previous => previous.pageKey === pageKey ? { items: [], pageKey: '' } : previous);
  }, [enabled, pageKey, registerToc, items, disabled]);
}

export function PilotLogo() {
  const { theme } = useDesignPilot();
  return <span className={`hp-p4-logo${theme === 'dark' ? ' hp-p4-logo--orange' : ''}`}>
    <img src="/design-p4/logo.svg" alt="Humorpedia — энциклопедия юмора" width="236" height="48" />
  </span>;
}

export function ThemeControl() {
  const { theme, setThemeChoice } = useDesignPilot();
  const isDark = theme === 'dark';
  const Icon = isDark ? Sun : Moon;
  const label = isDark ? 'Включить светлую тему' : 'Включить тёмную тему';
  return <button type="button" className="hp-p4-theme" title={label} aria-label={label}
    onClick={() => setThemeChoice(isDark ? 'light' : 'dark')}>
    <Icon size={19} aria-hidden="true" />
  </button>;
}

export function DesignPilotFrame({ children, header, footer, correction }) {
  const { enabled, theme, toc, pageKey, setRailTarget } = useDesignPilot();
  const wrapperRef = useRef(null);
  if (!enabled) return <>{header}{children}{correction}{footer}</>;
  return <div ref={wrapperRef} className="hp-p4" data-theme={theme}>
    <a href="#hp-p4-main" className="hp-p4-skip">Перейти к содержанию</a>
    {header}
    <div className={`hp-p4-body${toc.length ? ' hp-p4-body--with-toc' : ''}`}>
      {toc.length > 0 && <PageToc key={pageKey} items={toc} supplementTargetRef={setRailTarget} />}
      <main id="hp-p4-main" className="hp-p4-content" tabIndex={-1}>{children}</main>
    </div>
    {correction}
    {footer === undefined ? <footer className="hp-p4-footer">
      <Link to="/" aria-label="На главную"><PilotLogo /></Link>
      <p>Энциклопедия российского юмора и КВН</p>
      <nav aria-label="Информация">
        <Link to="/about">О проекте</Link>
        <Link to="/articles/support">Поддержать проект</Link>
        <Link to="/contacts">Контакты</Link>
        <Link to="/policy">Конфиденциальность</Link>
      </nav>
    </footer> : footer}
  </div>;
}
