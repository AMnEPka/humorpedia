import { usePublicPageReady } from '../utils/htmlPilot';
import { useDesignPilot } from '../design-p4/DesignPilot';
import { PageBreadcrumbs } from '../design-p4/PageFamily';

export default function ServicePage({ title, children }) {
  const { enabled } = useDesignPilot();
  usePublicPageReady();
  return (
    <div className={enabled ? 'hp-family-page hp-family-page--reading' : 'max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 py-8'}>
      <PageBreadcrumbs current={title} />
      <h1 className="text-3xl font-bold mb-6">{title}</h1>
      <div className={enabled ? 'hp-service-copy' : 'prose prose-blue max-w-none'}>{children}</div>
    </div>
  );
}
