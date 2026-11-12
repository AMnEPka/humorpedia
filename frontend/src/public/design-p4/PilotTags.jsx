import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronDown } from 'lucide-react';
import { badgeVariants } from '@/components/ui/badge';

export default function PilotTags({ tags }) {
  const [expanded, setExpanded] = useState(false);
  if (!tags?.length) return null;

  return <div className={`hp-p4-profile-tags${expanded ? ' hp-p4-profile-tags--expanded' : ''}`} role="group" aria-label="Теги">
    {tags.map((tag, index) => <Link key={index} className={`${badgeVariants({ variant: 'outline' })} hp-p4-profile-tag`}
      to={`/tags/${encodeURIComponent(tag)}`}>{tag}</Link>)}
    {tags.length > 3 && <button type="button" className={`hp-p4-profile-tags-toggle${tags.length <= 7 ? ' hp-p4-profile-tags-toggle--mobile' : ''}`}
      aria-expanded={expanded} onClick={() => setExpanded(value => !value)}>
      {expanded ? 'Свернуть теги' : 'Все теги'}
      <ChevronDown size={15} aria-hidden="true" />
    </button>}
  </div>;
}
