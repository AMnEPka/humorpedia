import { useRef } from 'react';
import { Building2, CircleAlert, Clapperboard, FileText, Loader2, Newspaper, PanelsTopLeft, Search, Trophy, UserRound, Users, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { teamUrl } from '@/utils/teams';
import './PilotSearch.css';

const typeInfo = {
  person: ['Персона', UserRound],
  team: ['Команда', Users],
  show: ['Шоу', Clapperboard],
  article: ['Статья', FileText],
  content: ['Содержимое', FileText],
  news: ['Новость', Newspaper],
  wiki: ['Вики', FileText],
  section: ['Раздел', PanelsTopLeft],
  page: ['Страница', FileText],
  kvn: ['КВН', Trophy],
  city: ['Город', Building2],
  quiz: ['Квиз', Trophy],
};

export function pilotSearchLabel(type, item) {
  const label = typeInfo[type]?.[0] || type;
  if (type !== 'team') return label;
  const path = item.path || teamUrl(item);
  if (path?.startsWith('/kvn/teams/')) {
    const city = item.city || item.facts?.['Город'] || item.facts?.city || item.context;
    return [label, 'КВН', city === 'КВН' ? '' : city].filter(Boolean).join(' · ');
  }
  return `${label} · ${item.show?.title || item.context || 'Шоу'}`;
}

export function PilotSearchIcon({ type }) {
  const Icon = typeInfo[type]?.[1] || FileText;
  return <Icon className="hp-p4-search-result-icon" size={22} aria-hidden="true" />;
}

export function PilotSearchActions({ query, onClear, clearLabel, submitLabel }) {
  return <>
    {query && <button type="button" className="hp-p4-search-clear" aria-label={clearLabel} onClick={onClear}>
      <X size={18} aria-hidden="true" />
    </button>}
    <button type="submit" className="hp-p4-search-submit" aria-label={submitLabel}>
      <img src="/design-p4/search-mark.svg" alt="" width="21" height="24" />
    </button>
  </>;
}

export function PilotCatalogSearch({ id, query, onChange, onSubmit, placeholder, clearLabel, submitLabel }) {
  const input = useRef(null);

  return <form className="hp-p4-search-form hp-p4-catalog-search" onSubmit={onSubmit} role="search">
    <Input ref={input} id={id} type="search" aria-label={placeholder} placeholder={placeholder}
      value={query} onChange={event => onChange(event.target.value)} />
    <PilotSearchActions query={query} clearLabel={clearLabel} submitLabel={submitLabel} onClear={() => {
      onChange('');
      input.current?.focus();
    }} />
  </form>;
}

export function PilotSearchPending() {
  return <>
    <p className="hp-p4-search-status" role="status"><Loader2 size={20} className="animate-spin" aria-hidden="true" /> Ищем…</p>
    <div className="hp-p4-search-skeleton" aria-hidden="true">
      {[0, 1, 2].map(row => <div key={row}><span /><span /></div>)}
    </div>
  </>;
}

export function PilotSearchMessage({ title, children, onRetry }) {
  const Icon = onRetry ? CircleAlert : Search;
  return <div className="hp-p4-search-message" role={onRetry ? 'alert' : 'status'}>
    <Icon size={22} aria-hidden="true" />
    <div>
      <h2>{title}</h2>
      <p>{children}</p>
      {onRetry && <Button className="min-h-11" onClick={onRetry}>Повторить поиск</Button>}
    </div>
  </div>;
}
