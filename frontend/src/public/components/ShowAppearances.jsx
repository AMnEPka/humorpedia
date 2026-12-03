import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Clapperboard } from 'lucide-react';
import { publicApi } from '../utils/api';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';

const RESULT_LABELS = { winner: 'Победитель', finalist: 'Финалист', participant: 'Участник' };
const RESULT_ORDER = ['Победитель', 'Финалист', 'Участник'];

export function groupProjectAppearances(items = []) {
  const groups = new Map();
  items.forEach((item) => {
    const label = RESULT_LABELS[item.achievement]
      || /^(.+?) проекта «/.exec(item.caption || '')?.[1]
      || 'Участник';
    if (!groups.has(label)) groups.set(label, { label, items: [] });
    groups.get(label).items.push(item);
  });
  const rank = (label) => RESULT_ORDER.includes(label) ? RESULT_ORDER.indexOf(label) : RESULT_ORDER.length;
  return [...groups.values()].sort((a, b) => rank(a.label) - rank(b.label));
}

export function ProjectResultList({ items = [] }) {
  return <ul className="space-y-2 text-sm text-gray-700">
    {groupProjectAppearances(items).map((group) => (
      <li key={group.label} data-project-role={group.label}>
        <span className="font-medium">{group.label}:</span>{' '}
        {group.items.map((item, index) => (
          <span key={item.id || `${item.show_id}:${index}`}>
            {index > 0 && ', '}
            <ProjectCaption item={item} />
          </span>
        ))}
      </li>
    ))}
  </ul>;
}

function ProjectName({ title, url }) {
  return url ? <Link to={url} className="text-blue-700 underline underline-offset-2 hover:text-blue-900">{title}</Link> : title;
}

export function ProjectCaption({ item = {} }) {
  const appearanceUrl = item.link_url || item.appearance_url;
  const teamUrl = item.show_url && appearanceUrl?.startsWith(`${item.show_url.replace(/\/$/, '')}/teams/`)
    ? appearanceUrl : null;
  if (item.achievement && item.show_title) {
    const groupKind = { team: 'команды', duet: 'дуэта', trio: 'трио', group: 'группы' }[item.group_kind];
    return <>«<ProjectName title={item.show_title} url={item.show_url} />»
      {item.group_name && groupKind && <> в составе {groupKind} «<ProjectName title={item.group_name} url={teamUrl} />»</>}
    </>;
  }

  // Совместимость со старой выдачей без структурированного результата и состава.
  const caption = String(item.caption || '');
  const showTitle = item.show_title || /проекта «([^»]+)»/.exec(caption)?.[1];
  const showUrl = item.show_url;
  const groupName = item.group_name || /в составе (?:команды|дуэта|трио|группы) «(.+)»$/.exec(caption)?.[1];
  const targets = [{ title: showTitle, url: showUrl }, { title: groupName, url: teamUrl }];
  const parts = [];
  const titleIndex = caption.indexOf(`«${showTitle}»`);
  let offset = titleIndex >= 0 ? titleIndex : 0;
  targets.forEach(({ title, url }) => {
    if (!title || !url) return;
    const index = caption.indexOf(`«${title}»`, offset);
    if (index < 0) return;
    parts.push(caption.slice(offset, index + 1));
    parts.push(<ProjectName key={`${url}:${index}`} title={title} url={url} />);
    offset = index + title.length + 1;
  });
  parts.push(caption.slice(offset));
  return <>{parts}</>;
}

export default function ShowAppearances({ personId, appearances }) {
  const [items, setItems] = useState([]);
  useEffect(() => {
    if (appearances !== undefined) return undefined;
    let active = true;
    setItems([]);
    if (!personId) return undefined;
    const request = publicApi.getPersonShows(personId);
    request.then(({ data }) => { if (active) setItems(data.items || []); }).catch(() => {});
    return () => { active = false; };
  }, [personId, appearances]);
  const visibleItems = appearances !== undefined ? appearances : items;
  if (!visibleItems.length) return null;
  return <ShowAppearancesCard items={visibleItems} />;
}

export function ShowAppearancesCard({ items }) {
  return (
    <Card id="section-shows" className="scroll-mt-20">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Clapperboard className="h-5 w-5 text-blue-600" /> Участие в других проектах
        </CardTitle>
      </CardHeader>
      <CardContent>
        <ProjectResultList items={items} />
      </CardContent>
    </Card>
  );
}
