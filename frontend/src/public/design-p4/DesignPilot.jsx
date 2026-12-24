import { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Moon, Sun } from 'lucide-react';
import { THEME_STORAGE_KEY, browserStorage, readStorage, validTheme, writeStorage } from './pilotPreferences';
import PageToc from './PageToc';
import './DesignPilot.css';
import { usePublicPreview, usePublicWindow } from '../utils/previewMode';
import { useAdLayoutPreview } from '../utils/adLayoutPreview';
import { AdPreviewRails } from '../components/AdLayoutPreview';
import { PublicAdRails } from '../components/PublicAdPlacements';

const noop = () => {};
const PilotContext = createContext({ enabled: false, theme: 'light', themeChoice: 'system', setThemeChoice: noop, registerToc: noop, homeLinks: [], registerHomeLinks: noop, railTarget: null, setRailTarget: noop });
export const useDesignPilot = () => useContext(PilotContext);

export function DesignPilotProvider({ children }) {
  const browserWindow = usePublicWindow();
  const preview = usePublicPreview();
  const location = useLocation();
  const pageKey = location.pathname + location.search;
  const enabled = true;
  const [themeChoice, setChoice] = useState(() => validTheme(readStorage(browserStorage('localStorage', browserWindow), THEME_STORAGE_KEY)));
  const [systemDark, setSystemDark] = useState(() => browserWindow?.matchMedia?.('(prefers-color-scheme: dark)').matches || false);
  const [toc, setToc] = useState({ items: [], pageKey: '' });
  const [homeLinks, setHomeLinks] = useState({ items: [], pageKey: '' });
  const [railTarget, setRailTarget] = useState(null);

  useEffect(() => {
    const media = browserWindow.matchMedia?.('(prefers-color-scheme: dark)');
    if (!media) return undefined;
    const update = event => setSystemDark(event.matches);
    if (media.addEventListener) media.addEventListener('change', update);
    else media.addListener?.(update);
    return () => {
      if (media.removeEventListener) media.removeEventListener('change', update);
      else media.removeListener?.(update);
    };
  }, [browserWindow]);

  const value = useMemo(() => ({
    enabled,
    theme: themeChoice === 'system' ? (systemDark ? 'dark' : 'light') : themeChoice,
    themeChoice,
    setThemeChoice: choice => {
      const next = validTheme(choice);
      setChoice(next);
      if (!preview) writeStorage(browserStorage('localStorage', browserWindow), THEME_STORAGE_KEY, next);
    },
    pageKey,
    toc: toc.pageKey === pageKey && !/^\/(?:$|news(?:\/|$)|quizzes(?:\/|$))/.test(location.pathname) ? toc.items : [],
    registerToc: setToc,
    homeLinks: homeLinks.pageKey === pageKey && location.pathname === '/' ? homeLinks.items : [],
    registerHomeLinks: setHomeLinks,
    railTarget,
    setRailTarget,
  }), [enabled, themeChoice, systemDark, pageKey, toc, homeLinks, location.pathname, railTarget, browserWindow, preview]);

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

export function useHomeCatalogLinks(links) {
  const { pageKey, registerHomeLinks } = useDesignPilot();
  useEffect(() => {
    registerHomeLinks({ items: links || [], pageKey });
    return () => registerHomeLinks(previous => previous.pageKey === pageKey ? { items: [], pageKey: '' } : previous);
  }, [links, pageKey, registerHomeLinks]);
}

export function PilotLogo() {
  const { theme } = useDesignPilot();
  return <span className={`hp-p4-logo${theme === 'dark' ? ' hp-p4-logo--orange' : ''}`}>
    <img src="/design-p4/logo.svg" alt="Humorpedia — энциклопедия юмора" width="307" height="44" />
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

export function DesignPilotFrame({ children, header, banner, footer, correction }) {
  const { theme, toc, pageKey, setRailTarget } = useDesignPilot();
  const wrapperRef = useRef(null);
  const adLayoutPreview = useAdLayoutPreview();
  return <div ref={wrapperRef} className={`hp-p4${adLayoutPreview ? ' hp-ad-layout-preview' : ''}`} data-theme={theme}>
    <a href="#hp-p4-main" className="hp-p4-skip">Перейти к содержанию</a>
    {header}
    {adLayoutPreview && <AdPreviewRails />}
    {!adLayoutPreview && <PublicAdRails />}
    {banner}
    <div className={`hp-p4-body${toc.length ? ' hp-p4-body--with-toc' : ''}`}>
      {toc.length > 0 && <PageToc key={pageKey} items={toc} supplementTargetRef={setRailTarget} />}
      <main id="hp-p4-main" className="hp-p4-content public-content" tabIndex={-1}>{children}</main>
    </div>
    {correction}
    {footer === undefined ? <footer className="hp-p4-footer">
      <Link to="/" aria-label="На главную"><PilotLogo /></Link>
      <p>Энциклопедия нашего юмора</p>
      <nav aria-label="Информация">
        <Link to="/support">Поддержать проект</Link>
        <Link to="/contacts">Контакты</Link>
        <Link to="/policy">Конфиденциальность</Link>
      </nav>
    </footer> : footer}
  </div>;
}
