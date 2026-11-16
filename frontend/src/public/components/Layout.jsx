import React, { Suspense } from 'react';
import { Outlet } from 'react-router-dom';
import Header from './Header';
import { useHtmlPilotNavigation } from '../utils/htmlPilot';
import Footer from './Footer';
import { DesignPilotFrame, DesignPilotProvider, useDesignPilot } from '../design-p4/DesignPilot';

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
  const { enabled } = useDesignPilot();
  if (enabled) return (
    <DesignPilotFrame
      header={<Header designPilot />}
      correction={<Suspense fallback={null}><CorrectionSuggestionButton /></Suspense>}
    >
      <PublicOutlet />
    </DesignPilotFrame>
  );
  return (
    <div className="min-h-screen flex flex-col bg-gray-50">
      <Header />
      <main className="flex-1">
        <Outlet />
      </main>
      <Suspense fallback={null}>
        <CorrectionSuggestionButton />
      </Suspense>
      <Footer />
    </div>
  );
}

export default function Layout() {
  return <DesignPilotProvider defaultEnabled><PublicShell /></DesignPilotProvider>;
}
