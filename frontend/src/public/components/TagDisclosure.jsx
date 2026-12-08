import { useEffect, useId, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { ChevronDown } from 'lucide-react';
import './TagDisclosure.css';

export function useTagDisclosure(tags) {
  const [expanded, setExpanded] = useState(false);
  const listId = `tags-${useId()}`;
  const { pathname } = useLocation();
  const tagsKey = JSON.stringify(tags);
  useEffect(() => setExpanded(false), [pathname, tagsKey]);
  return {
    expanded,
    listId,
    toggle: () => setExpanded(value => !value),
    toggleClassName: tags.length <= 7 ? 'hp-tag-toggle--mobile' : '',
  };
}

export function TagDisclosureButton({ count, disclosure, className = '', responsive = true, wrapContent = false }) {
  if (count <= 3) return null;
  const label = disclosure.expanded ? 'Свернуть теги' : 'Все теги';
  const icon = <ChevronDown size={15} aria-hidden="true" />;
  return <button type="button"
    className={`${className}${responsive ? ` ${disclosure.toggleClassName}` : ''}`}
    aria-controls={disclosure.listId} aria-expanded={disclosure.expanded} onClick={disclosure.toggle}>
    {wrapContent ? <span>{label}{icon}</span> : <>{label}{icon}</>}
  </button>;
}
