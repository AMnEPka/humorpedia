import { TEAM_PROJECTS_TITLE } from '../components/TeamProjects';

jest.mock('../utils/api', () => ({ __esModule: true, default: {} }));

import { teamTocItems, ModuleRenderer } from './TeamDetailPage';
import { renderToStaticMarkup } from 'react-dom/server';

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

test('pilot chronology links to the rendered module while existing year anchors stay compatible', () => {
  const timeline = { id: 'chronology', type: 'timeline', data: { title: 'Хронология', events: [{ year: 2000, title: 'Образование команды' }] } };
  const items = teamTocItems([timeline, modules[0]], 'sections', false, true);
  expect(items[0]).toEqual({ id: 'p4-team-timeline-chronology', label: 'Хронология', icon: 'timeline' });
  const html = renderToStaticMarkup(<ModuleRenderer module={timeline} />);
  expect(html).toContain('id="p4-team-timeline-chronology"');
  expect(html).toContain('id="timeline-2000"');
  expect(teamTocItems([timeline], 'sections', false)).toEqual([]);
});

test('pilot omits secondary roster modules replaced by the single rendered roster', () => {
  const rosters = ['roster-one', 'roster-two'].map(id => ({ id, type: 'text_block', data: { title: 'Состав команды' } }));
  expect(teamTocItems(rosters, 'sections', false, true, {
    replacedRosterIds: new Set(['roster-one', 'roster-two']), firstRosterId: 'roster-one',
  }).map(item => item.id)).toEqual(['section-roster-one']);
  expect(teamTocItems(rosters, 'sections').map(item => item.id)).toEqual(['section-roster-one', 'section-roster-two']);
});
