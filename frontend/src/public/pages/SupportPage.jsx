import { useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { Link } from 'react-router-dom';
import { PageBreadcrumbs } from '../design-p4/PageFamily';
import ModuleRenderer from '../components/ModuleRenderer';
import publicApi from '../utils/api';
import { sanitizeHTML } from '../utils/sanitize';
import { usePublicPageReady } from '../utils/htmlPilot';

export default function SupportPage() {
  const [page, setPage] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  usePublicPageReady({ loading, error });
  useEffect(() => {
    let active = true;
    publicApi.getSupportPage().then(({ data }) => {
      if (active) setPage(data);
    }).catch(failure => {
      if (active) setError(failure);
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, []);
  if (loading) return <div className="flex justify-center py-12" role="status" aria-label="Загрузка страницы">
    <Loader2 className="h-8 w-8 animate-spin" />
  </div>;
  if (error || !page) return <div className="hp-family-page hp-family-page--reading">
    <h1>{error?.response?.status === 404 ? 'Страница не найдена' : 'Не удалось загрузить страницу'}</h1>
    <Link to="/">На главную</Link>
  </div>;
  const modules = [...(page.modules || [])].filter(module => module.visible !== false)
    .sort((a, b) => (a.order || 0) - (b.order || 0));
  return <div className="hp-family-page hp-family-page--reading">
    <PageBreadcrumbs current={page.title} />
    <h1 className="text-3xl font-bold mb-6">{page.title}</h1>
    <div className="hp-service-copy">
      {page.excerpt && <p>{page.excerpt}</p>}
      {page.modules?.length ? modules.map((module, index) => <ModuleRenderer key={module.id || index} module={module} />)
        : <div dangerouslySetInnerHTML={{ __html: sanitizeHTML(page.content || '') }} />}
    </div>
  </div>;
}
