import { personTocItems } from './personTocItems';

test('contents list populated timeline events with their original module and event indexes', () => {
  const modules = [
    { type: 'gallery' },
    { type: 'text_block', data: { title: 'Биография' } },
    { type: 'timeline', data: { content_html: '<p>История</p>' } },
    { type: 'timeline', data: { events: [null, { year: '2020' }, { title: 'Выступление' }] } },
    { type: 'timeline', data: { events: [{ description: 'Подробности' }] } },
  ];
  expect(personTocItems(modules)).toEqual([
    { id: 'timeline-3-event-1', title: '2020' },
    { id: 'timeline-3-event-2', title: 'Выступление' },
    { id: 'timeline-4-event-0', title: 'Событие 1' },
  ]);
});
