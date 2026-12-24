import { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { usePublicPreview, usePublicWindow } from '../utils/previewMode';
import { hasPublicAdSession, isRestrictedAdPath } from '../utils/adfinity';
import { useAdPreviewRailsAvailable } from '../utils/adLayoutPreview';
import { usePublicAdRailGeometry } from '../utils/publicAdPlacements';
import './ProfileAdSlot.css';

const DESKTOP_LAYOUT = '(min-width: 1100px)';

export default function ProfileAdSlot() {
  const preview = usePublicPreview();
  const browserWindow = usePublicWindow();
  const externalPreviewRails = useAdPreviewRailsAvailable();
  const externalPublicRails = usePublicAdRailGeometry();
  const { pathname } = useLocation();
  const allowed = !preview && !isRestrictedAdPath(pathname) && !/^\/+editor(?:\/|$)/i.test(pathname) && hasPublicAdSession(browserWindow);
  const [desktop, setDesktop] = useState(() => Boolean(browserWindow?.matchMedia?.(DESKTOP_LAYOUT).matches));

  useEffect(() => {
    if (!allowed) return undefined;
    const media = browserWindow?.matchMedia?.(DESKTOP_LAYOUT);
    if (!media) return undefined;
    const update = event => setDesktop(event.matches);
    setDesktop(media.matches);
    if (media.addEventListener) media.addEventListener('change', update);
    else media.addListener?.(update);
    return () => {
      if (media.removeEventListener) media.removeEventListener('change', update);
      else media.removeListener?.(update);
    };
  }, [allowed, browserWindow]);

  if (!allowed || !desktop || externalPreviewRails || externalPublicRails) return null;
  return <aside key={pathname} className="hp-profile-ad-slot" aria-label="Реклама">
    <div className="hp-profile-ad-box">
      <div className="adfinity_block_20913" />
    </div>
  </aside>;
}
