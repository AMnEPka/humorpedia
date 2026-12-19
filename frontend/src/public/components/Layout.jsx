import React, { Suspense, useEffect } from 'react';
import { Outlet } from 'react-router-dom';
import Header from './Header';
import HeaderAdSlot from './HeaderAdSlot';
import { connectPublicAds } from '../utils/adfinity';
import { useHtmlPilotNavigation } from '../utils/htmlPilot';
import { DesignPilotFrame, DesignPilotProvider } from '../design-p4/DesignPilot';

const CorrectionSuggestionButton = React.lazy(() => import('./CorrectionSuggestionButton'));

function PublicOutlet() {
  return (
    <Suspense fallback={<p className="hp-public-loading" role="status">Загрузка страницы…</p>}>
      <Outlet />
    </Suspense>
  );
}

function PublicShell() {
  useHtmlPilotNavigation();
  useEffect(() => connectPublicAds(), []);
  return (
    <DesignPilotFrame
      header={<Header />}
      banner={<HeaderAdSlot framed />}
      correction={<Suspense fallback={null}><CorrectionSuggestionButton /></Suspense>}
    >
      <PublicOutlet />
    </DesignPilotFrame>
  );
}

export default function Layout() {
  return <DesignPilotProvider><PublicShell /></DesignPilotProvider>;
}
