export function personTimelineEvents(module, moduleIndex) {
  if (module.type !== 'timeline' || !Array.isArray(module.data?.events)) return [];
  return module.data.events.flatMap((event, eventIndex) => {
    const date = event?.date || event?.year;
    if (!date && !event?.title && !event?.description) return [];
    return [{
      id: `timeline-${moduleIndex}-event-${eventIndex}`,
      title: event.title || date || `Событие ${eventIndex + 1}`,
      date,
      description: event.description,
    }];
  });
}

export function personTocItems(modules) {
  return modules.flatMap(personTimelineEvents).map(({ id, title }) => ({ id, title }));
}
