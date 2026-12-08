import { Link } from 'react-router-dom';
import { usePublicPageReady } from '../utils/htmlPilot';

const notFoundError = { response: { status: 404 } };

export default function NotFoundPage() {
  usePublicPageReady({ error: notFoundError });
  return <div className="hp-family-page hp-family-page--reading">
    <h1 className="text-3xl font-bold mb-6">Страница не найдена</h1>
    <Link to="/">На главную</Link>
  </div>;
}
