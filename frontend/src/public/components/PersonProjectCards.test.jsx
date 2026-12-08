import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';

jest.mock('../utils/api', () => ({
  __esModule: true,
  default: { getPersonCareer: jest.fn() },
  publicApi: { getPersonShows: jest.fn() },
}));

import { PersonCareerContent, kvnCareerTeams } from './competitions/PersonCareer';
import { ProjectCaption, ShowAppearancesCard } from './ShowAppearances';

test('person career keeps only KVN teams and hides season and year labels', () => {
  const teams = [
    {
      membership: { _id: 'kvn', roles: ['капитан'], from_year: 2015 },
      team: { name: 'Экскурсия по городу', slug: 'ekskursiya', show_id: null },
      seasons: [{ _id: 'season', season_year: 2016 }],
    },
    {
      membership: { _id: 'show', roles: [] },
      team: { name: 'Фантастические', slug: 'fantasticheskie', show_id: 'improv' },
      seasons: [],
    },
  ];

  const kvnTeams = kvnCareerTeams(teams);
  const html = renderToStaticMarkup(
    <MemoryRouter><PersonCareerContent teams={kvnTeams} roleGroups={[]} /></MemoryRouter>
  );

  expect(kvnTeams).toHaveLength(1);
  expect(html).toContain('Команды КВН');
  expect(html).toContain('Экскурсия по городу');
  expect(html).toContain('капитан');
  expect(html).not.toContain('Фантастические');
  expect(html).not.toContain('2015');
  expect(html).not.toContain('2016');
  const doc = new DOMParser().parseFromString(html, 'text/html');
  expect(doc.querySelector('a').textContent).toBe('Экскурсия по городу');
  expect(doc.querySelector('a').classList.contains('underline')).toBe(true);
});

test('personal projects group two wins and five appearances directly from structured fields', () => {
  const items = Array.from({ length: 7 }, (_, index) => ({
    id: `project-${index}`, achievement: index < 2 ? 'winner' : 'participant',
    show_title: `Шоу ${index}`, show_url: `/shows/project-${index}`,
  }));
  const html = renderToStaticMarkup(<MemoryRouter><ShowAppearancesCard items={items} /></MemoryRouter>);
  const doc = new DOMParser().parseFromString(html, 'text/html');
  expect(doc.querySelectorAll('[data-project-role]')).toHaveLength(2);
  expect(doc.querySelector('[data-project-role="Победитель"]').querySelectorAll('a')).toHaveLength(2);
  expect(doc.querySelector('[data-project-role="Участник"]').querySelectorAll('a')).toHaveLength(5);
  expect(html).not.toContain('undefined');
});

test('missing optional caption, group and URL fields render safely without invented links', () => {
  const html = renderToStaticMarkup(<MemoryRouter><ShowAppearancesCard items={[
    { id: 'minimal', achievement: 'participant', show_title: 'Пример' },
  ]} /></MemoryRouter>);
  expect(html).toContain('Пример');
  expect(html).not.toContain('href=');
  expect(html).not.toContain('undefined');
  expect(renderToStaticMarkup(<ProjectCaption />)).toBe('');
});

test('previous API captions keep their group details and exact show and team links', () => {
  const html = renderToStaticMarkup(<MemoryRouter><ShowAppearancesCard items={[{
    id: 'legacy', caption: 'Финалист проекта «Суперлига» в составе команды «Вятка»',
    show_url: '/shows/superliga', link_url: '/shows/superliga/teams/vyatka',
  }]} /></MemoryRouter>);
  const doc = new DOMParser().parseFromString(html, 'text/html');
  expect([...doc.querySelectorAll('a')].map(link => [link.textContent, link.getAttribute('href')])).toEqual([
    ['Суперлига', '/shows/superliga'], ['Вятка', '/shows/superliga/teams/vyatka'],
  ]);
});

test('project card uses the selected target for individual and team entries', () => {
  const html = renderToStaticMarkup(
    <MemoryRouter>
      <ShowAppearancesCard items={[
        {
          id: 'team',
          achievement: 'participant', show_title: 'Импровизация. Команды',
          group_kind: 'team', group_name: 'Фантастические',
          caption: 'Участник проекта «Импровизация. Команды» в составе команды «Фантастические»',
          show_url: '/shows/improv-teams',
          link_url: '/shows/improv-teams/teams/fantasticheskie',
        },
        {
          id: 'person',
          achievement: 'winner', show_title: 'Рассмеши комика', group_kind: '', group_name: '',
          caption: 'Победитель проекта «Рассмеши комика»',
          show_url: '/shows/rassmeshi-komika',
          link_url: '/shows/rassmeshi-komika',
        },
      ]} />
    </MemoryRouter>
  );

  expect(html).toContain('Участие в других проектах');
  expect(html).toContain('href="/shows/improv-teams/teams/fantasticheskie"');
  expect(html).toContain('href="/shows/rassmeshi-komika"');
  const doc = new DOMParser().parseFromString(html, 'text/html');
  const links = [...doc.querySelectorAll('a')];
  expect(links.map(link => link.textContent)).toEqual(['Рассмеши комика', 'Импровизация. Команды', 'Фантастические']);
  expect(links.every(link => link.classList.contains('underline'))).toBe(true);
  expect(doc.querySelector('[data-project-role="Участник"]').textContent).toBe('Участник: «Импровизация. Команды» в составе команды «Фантастические»');
});
