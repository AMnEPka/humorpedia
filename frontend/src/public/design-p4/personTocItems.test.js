import { personTocItems } from './personTocItems';

test('person navigation follows the actual modules and inserted relation blocks in DOM order', () => {
  const modules = [
    { type: 'gallery', data: {} }, // Does not produce a TOC item, but occupies a module index.
    { type: 'text_block', data: { title: 'Биография' } },
    { type: 'timeline', data: { title: 'Хронология' } },
    { type: 'text', data: { title: 'Дополнение' } },
  ];
  const items = personTocItems(modules, {
    career: { teams: [{ team: { name: 'Команда КВН' } }], roles: [{ role: 'jury' }] },
    appearances: [{ id: 'show' }], insertIndex: 2,
  });
  expect(items.map(item => item.id)).toEqual([
    'section-1', 'section-career-teams', 'section-career-roles', 'section-shows', 'timeline-2', 'text-3',
  ]);
});

test('without a timeline, relations follow all content and empty relation blocks produce no links', () => {
  const modules = [{ type: 'text_block', data: { title: 'Биография' } }];
  expect(personTocItems(modules, { career: { teams: [{ team: { show_id: 'show' } }], roles: [] }, insertIndex: 1 }).map(item => item.id)).toEqual(['section-0']);
  expect(personTocItems(modules, { appearances: [{ id: 'show' }], insertIndex: 1 }).map(item => item.id)).toEqual(['section-0', 'section-shows']);
});
