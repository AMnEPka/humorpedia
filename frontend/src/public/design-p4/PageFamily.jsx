import { ChevronLeft, ChevronRight } from 'lucide-react';
import { Link } from 'react-router-dom';
import FittedImage from '@/components/FittedImage';
import { Button } from '@/components/ui/button';
import './PageFamily.css';

export function PageBreadcrumbs({ current, ancestors = [] }) {
  return <nav className="hp-team-crumbs hp-family-crumbs" aria-label="Хлебные крошки">
    <ol>
      {[{ path: '/', label: 'Главная' }, ...ancestors].map(({ path, label }) =>
        <li key={path}><Link to={path}>{label}</Link><span aria-hidden="true">›</span></li>)}
      <li aria-current="page">{current}</li>
    </ol>
  </nav>;
}

export function CatalogCoverCard({ title, to, image, item, children }) {
  return <li>
    <Link className="hp-p4-home-card hp-family-card" to={to}>
      <FittedImage className="hp-family-cover" src={image} fallbackKey={item} />
      <div>
        <h2>{title}</h2>
        {children}
      </div>
    </Link>
  </li>;
}

export function CatalogPagination({ page, totalPages, onPage }) {
  if (totalPages <= 1) return null;
  return <nav className="hp-family-pagination" aria-label="Страницы каталога">
    <Button variant="outline" size="icon" disabled={page <= 1}
      aria-label="Предыдущая страница" onClick={() => onPage(page - 1)}><ChevronLeft aria-hidden="true" /></Button>
    <span>Страница {page} из {totalPages}</span>
    <Button variant="outline" size="icon" disabled={page >= totalPages}
      aria-label="Следующая страница" onClick={() => onPage(page + 1)}><ChevronRight aria-hidden="true" /></Button>
  </nav>;
}
