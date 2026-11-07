// Keep every anchor tied to the original module index used by the renderer.
export function personTocItems(modules, { career, appearances = [], insertIndex }) {
  const moduleItems = (module, index) => {
    if (module.type === 'timeline') return [{ id: `timeline-${index}`, label: module.data?.title || 'Хронология', icon: 'timeline' }];
    if (module.type === 'text_block') return [{ id: `section-${index}`, label: module.data?.title || 'Биография', icon: /биограф/i.test(module.data?.title || 'Биография') ? 'person' : 'history' }];
    if (module.type === 'text') return [{ id: `text-${index}`, label: module.data?.title || 'Биография', icon: 'person' }];
    return [];
  };
  const items = modules.slice(0, insertIndex).flatMap(moduleItems);
  if (career?.teams?.some(({ team }) => !team?.show_id)) items.push({ id: 'section-career-teams', label: 'Команды КВН', icon: 'team' });
  if (career?.roles?.length) items.push({ id: 'section-career-roles', label: 'В турнирах', icon: 'results' });
  if (appearances.length) items.push({ id: 'section-shows', label: 'Участие в шоу', icon: 'shows' });
  return [...items, ...modules.slice(insertIndex).flatMap((module, index) => moduleItems(module, insertIndex + index))];
}
