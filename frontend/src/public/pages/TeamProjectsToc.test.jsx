import { TEAM_PROJECTS_TITLE } from '../components/TeamProjects';

jest.mock('../utils/api', () => ({ __esModule: true, default: {} }));

import { teamTocItems, ModuleRenderer } from './TeamDetailPage';
import { renderToStaticMarkup } from 'react-dom/server';
import { TeamTimeline } from '../design-p4/TeamProfile';

const modules = [
  { id: 'history', type: 'text_block', data: { title: 'История команды' } },
  {
    id: 'legacy-projects',
    type: 'text_block',
    data: { title: 'Сторонние проекты команды после/во время игры в КВН' },
  },
  { id: 'facts', type: 'text_block', data: { title: 'Интересные факты' } },
];

test('replaces the legacy TOC item with one dynamic project section at the same position', () => {
  expect(teamTocItems(modules, 'auto', true)).toEqual([
    { id: 'section-history', label: 'История команды', title: 'История команды' },
    { id: 'section-team-projects', label: TEAM_PROJECTS_TITLE, title: TEAM_PROJECTS_TITLE },
    { id: 'section-facts', label: 'Интересные факты', title: 'Интересные факты' },
  ]);
});

test('adds an automatic-only project section and omits an empty legacy item', () => {
  const withoutLegacy = modules.filter((module) => module.id !== 'legacy-projects');
  expect(teamTocItems(withoutLegacy, 'auto', true).at(-1)).toEqual({
    id: 'section-team-projects',
    label: TEAM_PROJECTS_TITLE,
    title: TEAM_PROJECTS_TITLE,
  });
  expect(teamTocItems(modules, 'auto', false).map((item) => item.label)).not.toContain(TEAM_PROJECTS_TITLE);
});

test('the classic chronology keeps existing year anchors', () => {
  const timeline = { id: 'chronology', type: 'timeline', data: { title: 'Хронология', events: [{ year: 2000, title: 'Образование команды' }] } };
  const html = renderToStaticMarkup(<ModuleRenderer module={timeline} />);
  expect(html).toContain('id="p4-team-timeline-chronology"');
  expect(html).toContain('id="timeline-2000"');
  expect(teamTocItems([timeline], 'sections', false)).toEqual([]);
  expect(teamTocItems([timeline], 'timeline')).toEqual([{ id: 'timeline-2000', label: 2000, title: 'Образование команды' }]);
});

test('timeline events have unique anchors within and across modules while each year keeps its first anchor', () => {
  const modules = [
    { id: 'first', events: [
      { year: 1997, title: 'Первое событие' },
      { year: 1997, title: 'Второе событие' },
      { year: 1998, title: 'Следующий год' },
    ] },
    { id: 'second', events: [
      { year: '1997', title: 'Другой модуль' },
      { year: 1998, title: 'Повтор следующего года' },
      { title: 'Без года' },
    ] },
  ];
  const host = document.createElement('div');
  host.innerHTML = renderToStaticMarkup(<TeamTimeline modules={modules} />);
  const events = [...host.querySelectorAll('ol > li')];
  const ids = events.filter(event => event.id).map(event => event.id);

  expect(new Set(ids).size).toBe(ids.length);
  expect(host.querySelector('#timeline-1997 h3').textContent).toBe('Первое событие');
  expect(host.querySelector('#timeline-1998 h3').textContent).toBe('Следующий год');
  expect(events.map(event => event.querySelector('h3').textContent)).toEqual([
    'Первое событие', 'Второе событие', 'Следующий год', 'Другой модуль', 'Повтор следующего года', 'Без года',
  ]);
  expect(events[5].id).toBe('');
});

test('the classic table of contents includes secondary roster modules', () => {
  const rosters = ['roster-one', 'roster-two'].map(id => ({ id, type: 'text_block', data: { title: 'Состав команды' } }));
  expect(teamTocItems(rosters, 'sections').map(item => item.id)).toEqual(['section-roster-one', 'section-roster-two']);
});
