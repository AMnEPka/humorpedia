import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

const emptyTabs = data => Array.isArray(data?.tabs) ? data.tabs : [];

export default function StaticCardCollectionEditor({ data = {}, onChange }) {
  const tabs = emptyTabs(data);
  const [selectedTabIndex, setSelectedTabIndex] = useState(0);
  const [selectedGroupIndex, setSelectedGroupIndex] = useState(0);
  const tabIndex = Math.min(selectedTabIndex, Math.max(0, tabs.length - 1));
  const tab = tabs[tabIndex];
  const groups = Array.isArray(tab?.groups) ? tab.groups : [];
  const groupIndex = Math.min(selectedGroupIndex, Math.max(0, groups.length - 1));
  const group = groups[groupIndex];
  const cards = Array.isArray(group?.cards) ? group.cards : [];

  const updateTabs = nextTabs => onChange({ ...data, tabs: nextTabs });
  const updateTab = changes => updateTabs(tabs.map((item, index) => index === tabIndex ? { ...item, ...changes } : item));
  const updateGroups = nextGroups => updateTab({ groups: nextGroups });
  const updateGroup = changes => updateGroups(groups.map((item, index) => index === groupIndex ? { ...item, ...changes } : item));
  const updateCards = nextCards => updateGroup({ cards: nextCards });
  const updateCard = (cardIndex, changes) => updateCards(cards.map((card, index) => index === cardIndex ? { ...card, ...changes } : card));

  const addTab = () => {
    updateTabs([...tabs, { id: globalThis.crypto.randomUUID(), title: 'Новая вкладка', groups: [] }]);
    setSelectedTabIndex(tabs.length);
    setSelectedGroupIndex(0);
  };
  const removeTab = () => {
    if (!tabs.length) return;
    const nextTabs = tabs.filter((_, index) => index !== tabIndex);
    updateTabs(nextTabs);
    setSelectedTabIndex(Math.min(tabIndex, Math.max(0, nextTabs.length - 1)));
    setSelectedGroupIndex(0);
  };
  const addGroup = () => {
    updateGroups([...groups, { title: 'Новая группа', cards: [] }]);
    setSelectedGroupIndex(groups.length);
  };
  const removeGroup = () => {
    if (!groups.length) return;
    const nextGroups = groups.filter((_, index) => index !== groupIndex);
    updateGroups(nextGroups);
    setSelectedGroupIndex(Math.min(groupIndex, Math.max(0, nextGroups.length - 1)));
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="min-w-48 flex-1 space-y-1">
          <span className="block text-sm font-medium">Вкладка</span>
          <select aria-label="Вкладка" className="h-9 w-full rounded-md border bg-background px-3" value={tabs.length ? tabIndex : ''} disabled={!tabs.length} onChange={event => {
            setSelectedTabIndex(Number(event.target.value));
            setSelectedGroupIndex(0);
          }}>
            {tabs.map((item, index) => <option key={item.id || index} value={index}>{item.title || `Вкладка ${index + 1}`}</option>)}
          </select>
        </label>
        <Button type="button" variant="outline" onClick={addTab}>Добавить вкладку</Button>
        <Button type="button" variant="outline" disabled={!tabs.length} onClick={removeTab}>Удалить вкладку</Button>
      </div>

      {!!tabs.length && <>
        <label className="block max-w-xl space-y-1">
          <span className="text-sm font-medium">Название вкладки</span>
          <Input aria-label="Название вкладки" value={tab?.title || ''} onChange={event => updateTab({ title: event.target.value })} />
        </label>

        <div className="flex flex-wrap items-end gap-3">
          <label className="min-w-48 flex-1 space-y-1">
            <span className="block text-sm font-medium">Группа</span>
            <select aria-label="Группа" className="h-9 w-full rounded-md border bg-background px-3" value={groups.length ? groupIndex : ''} disabled={!groups.length} onChange={event => setSelectedGroupIndex(Number(event.target.value))}>
              {groups.map((item, index) => <option key={item.id || index} value={index}>{item.title || `Группа ${index + 1}`}</option>)}
            </select>
          </label>
          <Button type="button" variant="outline" onClick={addGroup}>Добавить группу</Button>
          <Button type="button" variant="outline" disabled={!groups.length} onClick={removeGroup}>Удалить группу</Button>
        </div>

        {group && <>
          <label className="block max-w-xl space-y-1">
            <span className="text-sm font-medium">Название группы</span>
            <Input aria-label="Название группы" value={group.title || ''} onChange={event => updateGroup({ title: event.target.value })} />
          </label>

          <div className="space-y-3">
            {cards.map((card, index) => <fieldset key={card.id || index} className="space-y-3 rounded-lg border p-3">
              <legend className="px-1 text-sm font-medium">Карточка {index + 1}</legend>
              <label className="block space-y-1"><span className="text-sm font-medium">Название карточки {index + 1}</span><Input aria-label={`Название карточки ${index + 1}`} value={card.name || ''} onChange={event => updateCard(index, { name: event.target.value })} /></label>
              <label className="block space-y-1"><span className="text-sm font-medium">Изображение карточки {index + 1}</span><Input aria-label={`Изображение карточки ${index + 1}`} value={card.image || ''} onChange={event => updateCard(index, { image: event.target.value })} /></label>
              <label className="block space-y-1"><span className="text-sm font-medium">Ссылка карточки {index + 1}</span><Input aria-label={`Ссылка карточки ${index + 1}`} value={card.url || ''} onChange={event => updateCard(index, { url: event.target.value })} /></label>
              <Button type="button" variant="outline" size="sm" onClick={() => updateCards(cards.filter((_, cardIndex) => cardIndex !== index))}>Удалить карточку {index + 1}</Button>
            </fieldset>)}
            {!cards.length && <p className="text-sm text-muted-foreground">В группе пока нет карточек.</p>}
            <Button type="button" variant="outline" onClick={() => updateCards([...cards, { name: '', image: '', url: '' }])}>Добавить карточку</Button>
          </div>
        </>}
        {!groups.length && <p className="text-sm text-muted-foreground">Во вкладке пока нет групп.</p>}
      </>}
      {!tabs.length && <p className="text-sm text-muted-foreground">Добавьте вкладку, чтобы начать собирать карточки.</p>}
    </div>
  );
}
