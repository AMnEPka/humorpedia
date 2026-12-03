import { Link } from 'react-router-dom';
import { badgeVariants } from '@/components/ui/badge';
import { TagDisclosureButton, useTagDisclosure } from '../components/TagDisclosure';

export default function PilotTags({ tags }) {
  const disclosure = useTagDisclosure(tags || []);
  const { expanded, listId } = disclosure;
  if (!tags?.length) return null;

  return <div id={listId} data-expanded={expanded} className={`hp-tag-list hp-p4-profile-tags${expanded ? ' hp-p4-profile-tags--expanded' : ''}`} role="group" aria-label="Теги">
    {tags.map((tag, index) => <Link key={index} className={`${badgeVariants({ variant: 'outline' })} hp-p4-profile-tag hp-tag-item`}
      to={`/tags/${encodeURIComponent(tag)}`}>{tag}</Link>)}
    <TagDisclosureButton count={tags.length} disclosure={disclosure} className="hp-p4-profile-tags-toggle" />
  </div>;
}
