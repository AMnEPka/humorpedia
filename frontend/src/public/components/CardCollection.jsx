import { useState } from 'react';

function safeUrl(value) {
  if (typeof value !== 'string') return '';
  const url = value.trim();
  if (!url || url === '#') return '';
  if (/[\u0000-\u001f\u007f\\]/.test(url)) return '';
  if (/^(https?:\/\/)/i.test(url)) return url;
  if (/^[a-z][a-z\d+.-]*:/i.test(url) || url.startsWith('//')) return '';
  return url;
}

function CardItem({ card }) {
  const href = safeUrl(card.url);
  const image = safeUrl(card.image);
  const body = <>
    {image && <img className="mb-2 aspect-[3/4] w-full rounded object-contain" src={image} alt={card.image_alt || card.name || ''} loading="lazy" />}
    <span>{card.name}</span>
  </>;

  return (
    <li className="overflow-hidden rounded-lg border bg-card">
      {href ? <a className="block h-full p-3 text-blue-700 underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" href={href}>{body}</a> : <div className="p-3">{body}</div>}
    </li>
  );
}

export default function CardCollection({ data }) {
  const tabs = Array.isArray(data?.tabs) ? data.tabs : [];
  const [activeId, setActiveId] = useState(tabs[0]?.id);
  const activeTab = tabs.find(tab => tab.id === activeId) || tabs[0];
  if (!tabs.length) return null;

  const moveTab = (event, index) => {
    let nextIndex;
    if (event.key === 'ArrowRight' || event.key === 'ArrowDown') nextIndex = (index + 1) % tabs.length;
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') nextIndex = (index - 1 + tabs.length) % tabs.length;
    else if (event.key === 'Home') nextIndex = 0;
    else if (event.key === 'End') nextIndex = tabs.length - 1;
    else return;
    event.preventDefault();
    setActiveId(tabs[nextIndex].id);
    event.currentTarget.parentElement?.querySelectorAll('[role="tab"]')[nextIndex]?.focus();
  };

  return (
    <section className="space-y-4" aria-label="Карточки">
      <div role="tablist" aria-label="Разделы карточек" className="flex flex-wrap gap-2">
        {tabs.map((tab, index) => (
          <button key={tab.id} type="button" role="tab" aria-selected={(activeTab?.id === tab.id)} tabIndex={activeTab?.id === tab.id ? 0 : -1} onKeyDown={event => moveTab(event, index)} className={`rounded-md border px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${activeTab?.id === tab.id ? 'bg-primary text-primary-foreground' : 'bg-background hover:bg-muted'}`} onClick={() => setActiveId(tab.id)}>
            {tab.title}
          </button>
        ))}
      </div>
      <div role="tabpanel" className="space-y-6">
        {(activeTab?.groups || []).map((group, groupIndex) => (
          <section key={`${group.title}-${groupIndex}`} className="space-y-3">
            {group.title && <h3 className="text-lg font-semibold">{group.title}</h3>}
            <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">{(group.cards || []).map((card, cardIndex) => <CardItem key={`${card.name}-${cardIndex}`} card={card} />)}</ul>
          </section>
        ))}
      </div>
    </section>
  );
}
