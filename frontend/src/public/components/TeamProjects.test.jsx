import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';

jest.mock('../utils/api', () => ({ publicApi: { getPersonShows: jest.fn() } }));

import TeamProjects, {
  TEAM_PROJECTS_TITLE,
  hasManualTeamProjects,
  isTeamProjectsModule,
} from './TeamProjects';

const manualModule = {
  id: 'manual-projects',
  type: 'text_block',
  data: {
    title: 'Сторонние проекты команды после/во время игры в КВН',
    content: '<p>Авторское дополнение</p>',
  },
};

test('recognizes the legacy and current manual project block titles', () => {
  expect(isTeamProjectsModule(manualModule)).toBe(true);
  expect(isTeamProjectsModule({
    type: 'text_block',
    data: { title: TEAM_PROJECTS_TITLE },
  })).toBe(true);
  expect(isTeamProjectsModule({ type: 'text_block', data: { title: 'История команды' } })).toBe(false);
  expect(hasManualTeamProjects([manualModule])).toBe(true);
});

test('renders automatic projects and manual text in one section', () => {
  const html = renderToStaticMarkup(
    <MemoryRouter>
      <TeamProjects
        manualModules={[manualModule]}
        items={[{
          show_id: 'improv',
          show_title: 'Импровизация. Команды',
          show_url: '/shows/improv-teams',
          members: [
            {
              person_id: 'person',
              person_name: 'Антон Остерников',
              person_url: '/people/anton-osternikov',
              caption: 'Участник проекта «Импровизация. Команды»',
              appearance_url: '/shows/improv-teams',
            },
            {
              person_id: 'second-person',
              person_name: 'Второй участник',
              person_url: '/people/second-person',
              caption: 'Финалист проекта «Импровизация. Команды»',
              appearance_url: '/shows/improv-teams',
            },
          ],
        }]}
      />
    </MemoryRouter>
  );

  expect(html).toContain(TEAM_PROJECTS_TITLE);
  expect(html).toContain('href="/shows/improv-teams"');
  expect(html).not.toContain('href="/people/anton-osternikov"');
  expect(html).toContain('Антон Остерников');
  expect(html).toContain('Второй участник');
  expect(html).toContain('Участник');
  expect(html).toContain('Финалист');
  expect(html).toContain('underline');
  expect(html).toContain('Авторское дополнение');
  expect(html).not.toContain('По составу команды');
  expect(html).not.toContain('Дополнительная информация');
  expect(html).toContain('border-t');
  expect((html.match(new RegExp(TEAM_PROJECTS_TITLE, 'g')) || [])).toHaveLength(1);
});

test('preserves the team target on its title rather than a generic project label', () => {
  const html = renderToStaticMarkup(
    <MemoryRouter>
      <TeamProjects items={[{
        show_id: 'superliga',
        show_title: 'Суперлига',
        show_url: '/shows/superliga',
        members: [{
          person_id: 'person', person_name: 'Участник',
          caption: 'Участник проекта «Суперлига» в составе команды «Вятка»',
          achievement: 'participant', group_kind: 'team', group_name: 'Вятка',
          appearance_url: '/shows/superliga/teams/team',
        }],
      }]} />
    </MemoryRouter>
  );

  const doc = new DOMParser().parseFromString(html, 'text/html');
  expect(doc.querySelector('a[href="/shows/superliga/teams/team"]').textContent).toBe('Вятка');
  expect(html).not.toContain('к странице проекта');
});

test('keeps a manual-only section and hides a fully empty section', () => {
  const manualHtml = renderToStaticMarkup(
    <MemoryRouter><TeamProjects manualModules={[manualModule]} /></MemoryRouter>
  );
  const emptyHtml = renderToStaticMarkup(
    <MemoryRouter><TeamProjects manualModules={[]} items={[]} /></MemoryRouter>
  );

  expect(manualHtml).toContain('Авторское дополнение');
  expect(emptyHtml).toBe('');
});

test('underlines just the title in an unambiguous manual show link while preserving its HTML', () => {
  const html = renderToStaticMarkup(<MemoryRouter><TeamProjects manualModules={[{
    id: 'manual', data: { content: '<p>Победитель <a href="/shows/openmicrophone" title="Смотреть">шоу «<em>Открытый микрофон</em>»</a>. <a href="/people/author">Авторская справка</a></p>' },
  }]} /></MemoryRouter>);
  const doc = new DOMParser().parseFromString(html, 'text/html');
  const link = doc.querySelector('a[href="/shows/openmicrophone"]');
  expect(link.textContent).toBe('Открытый микрофон');
  expect(link.querySelector('em')).not.toBeNull();
  expect(link.getAttribute('title')).toBe('Смотреть');
  expect(link.classList.contains('underline')).toBe(true);
  expect(link.parentElement.textContent).toBe('Победитель шоу «Открытый микрофон». Авторская справка');
  expect(doc.querySelector('a[href="/people/author"]').outerHTML).toBe('<a href="/people/author">Авторская справка</a>');
});

test('keeps quotation marks outside manual show and team links without changing unrelated targets', () => {
  const content = '<p>Участник <a href="/shows/standup" title="Шоу">«<em>StandUp</em>»</a>, <a href="https://humorpedia.ru/kvn/teams/25">«25-я»</a>. <a href="https://other.example/shows/project">«Внешний проект»</a> <a href="/people/author">«Автор»</a></p>';
  const html = renderToStaticMarkup(<MemoryRouter><TeamProjects manualModules={[{ id: 'manual', data: { content } }]} /></MemoryRouter>);
  const doc = new DOMParser().parseFromString(html, 'text/html');
  const links = [...doc.querySelectorAll('a')];
  expect(links.map(link => link.textContent)).toEqual(['StandUp', '25-я', '«Внешний проект»', '«Автор»']);
  expect(links[0].getAttribute('href')).toBe('/shows/standup');
  expect(links[0].getAttribute('title')).toBe('Шоу');
  expect(links[0].querySelector('em').textContent).toBe('StandUp');
  expect(links[1].getAttribute('href')).toBe('https://humorpedia.ru/kvn/teams/25');
  expect(links[2].outerHTML).toBe('<a href="https://other.example/shows/project">«Внешний проект»</a>');
  expect(links[3].outerHTML).toBe('<a href="/people/author">«Автор»</a>');
  expect(links[0].parentElement.textContent).toBe('Участник «StandUp», «25-я». «Внешний проект» «Автор»');
});

test('shows each person once and groups their linked shows by result without losing group details', () => {
  const shows = [
    ['battle', 'Comedy Баттл', 'winner'],
    ['smeh', 'Смех без правил', 'winner'],
    ['club', 'Comedy Club', 'participant'],
    ['standup', 'Stand Up на ТНТ', 'participant'],
    ['liga', 'Убойная лига', 'participant'],
    ['night', 'Убойной ночи', 'participant'],
    ['evening', 'Убойный вечер', 'participant'],
  ];
  const html = renderToStaticMarkup(<MemoryRouter><TeamProjects items={shows.map(([id, title, result]) => ({
    show_id: id, show_title: title, show_url: `/shows/${id}`,
    members: [{
      person_id: 'belyj', person_name: 'Руслан Белый', person_url: '/people/ruslan-belyj',
      achievement: result, caption: `${result === 'winner' ? 'Победитель' : 'Участник'} проекта «${title}»${id === 'liga' ? ' в составе дуэта «Дуэт»' : ''}`,
      appearance_url: `/shows/${id}`, group_kind: id === 'liga' ? 'duet' : '', group_name: id === 'liga' ? 'Дуэт' : '',
    }],
  }))} /></MemoryRouter>);
  const doc = new DOMParser().parseFromString(html, 'text/html');
  expect(html.match(/Руслан Белый/g)).toHaveLength(1);
  const person = doc.querySelector('[data-project-person="belyj"]');
  const groups = [...person.querySelectorAll('[data-project-role]')];
  expect(groups.map(group => group.getAttribute('data-project-role'))).toEqual(['Победитель', 'Участник']);
  expect([...groups[0].querySelectorAll('a')].map(link => link.textContent)).toEqual(['Comedy Баттл', 'Смех без правил']);
  expect([...groups[1].querySelectorAll('a')].map(link => link.textContent)).toEqual(shows.slice(2).map(row => row[1]));
  expect(groups[1].textContent).toContain('в составе дуэта «Дуэт»');
  expect([...person.querySelectorAll('a')].map(link => link.getAttribute('href'))).toEqual(shows.map(row => `/shows/${row[0]}`));
  expect([...person.querySelectorAll('a')].every(link => link.classList.contains('underline'))).toBe(true);
});
