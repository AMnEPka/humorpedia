import { Building2, Clapperboard, FileText, Newspaper, PanelsTopLeft, Trophy, UserRound, Users } from 'lucide-react';
import { teamUrl } from '@/utils/teams';

const typeInfo = {
  person: ['Персона', UserRound],
  team: ['Команда', Users],
  show: ['Шоу', Clapperboard],
  article: ['Статья', FileText],
  news: ['Новость', Newspaper],
  wiki: ['Вики', FileText],
  section: ['Раздел', PanelsTopLeft],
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
