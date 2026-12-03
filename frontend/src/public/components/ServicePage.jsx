import { usePublicPageReady } from '../utils/htmlPilot';
import { PageBreadcrumbs } from '../design-p4/PageFamily';
export default function ServicePage({
  title,
  children
}) {
  usePublicPageReady();
  return <div className={'hp-family-page hp-family-page--reading'}>
      <PageBreadcrumbs current={title} />
      <h1 className="text-3xl font-bold mb-6">{title}</h1>
      <div className={'hp-service-copy'}>{children}</div>
    </div>;
}
