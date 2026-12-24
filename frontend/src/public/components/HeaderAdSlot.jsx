import { Link, useLocation } from 'react-router-dom';
import { hasPublicAdSession, isRestrictedAdPath } from '../utils/adfinity';
import { usePublicPreview, usePublicWindow } from '../utils/previewMode';
import { useDesignPilot } from '../design-p4/DesignPilot';
import { useAdLayoutPreview } from '../utils/adLayoutPreview';
import { AdPreviewPlaceholder } from './AdLayoutPreview';

export default function HeaderAdSlot({ framed = false }) {
  const preview = usePublicPreview();
  const browser = usePublicWindow();
  const { pathname } = useLocation();
  const { homeLinks } = useDesignPilot();
  const adLayoutPreview = useAdLayoutPreview();
  const allowed = !preview && !isRestrictedAdPath(pathname) && hasPublicAdSession(browser);
  const hasLinks = pathname === '/' && homeLinks.length > 0;
  if (!allowed && !hasLinks && !adLayoutPreview) return null;
  // Внутренний DOM создаёт общий контроллер, React управляет только пустым host.
  return <div className={`hp-header-ad-frame${framed ? ' hp-header-ad-frame--framed' : ''}`}>
    {hasLinks && <nav className="hp-p4-home-quick-links" aria-label="Каталоги">
      {homeLinks.map(({ path, label }, index) => <Link to={path} key={`${path}-${index}`}>{label}</Link>)}
    </nav>}
    {adLayoutPreview ? <AdPreviewPlaceholder placement="header" /> : allowed && <div className="hp-header-ad-host" data-hp-header-ad-host="" />}
  </div>;
}
