import { readFileSync } from 'node:fs';
import path from 'node:path';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';

jest.mock('../../utils/api', () => ({ __esModule: true, default: {}, publicApi: {} }));

import TeamRoster, { rosterHtml } from './TeamRoster';
import { ModuleRenderer } from '../../pages/TeamDetailPage';

test('former member links remain visibly blue', () => {
  const html = renderToStaticMarkup(
    <MemoryRouter>
      <TeamRoster members={{
        current: [],
        former: [{
          _id: 'former-1',
          person_name: 'Анна Бородина',
          person: { slug: 'anna-borodina', name: 'Анна Бородина' },
          roles: [],
        }],
      }} />
    </MemoryRouter>
  );

  expect(html).toContain('href="/people/anna-borodina"');
  expect(html).toContain('class="text-blue-700 hover:underline"');
  expect(html).not.toContain('text-gray-700 hover:text-blue-600');
});

test('manual roster rendering uses its imported module ID even after an editorial title change', () => {
  const module = { id: 'roster', type: 'text_block', data: { title: 'Наши участники', content: '<p>Игорь Давыдов – руководитель</p><p>История состава.</p>' } };
  const rosterMembers = { current: [{ person_name: 'Игорь Давыдов', source_ref: 'roster' }], roster_blocks: [{ module_id: 'roster', complete: false }] };
  const doc = new DOMParser().parseFromString(renderToStaticMarkup(<ModuleRenderer module={module} rosterMembers={rosterMembers} />), 'text/html');
  expect(doc.querySelector('.team-roster-entry').textContent).toBe('○Игорь Давыдов – руководитель');
  expect(doc.querySelector('.team-roster-text').lastElementChild.outerHTML).toBe('<p>История состава.</p>');
  const ordinary = renderToStaticMarkup(<ModuleRenderer module={module} />);
  expect(ordinary).not.toContain('class="team-roster-entry"');
});

test('marks only known people in the matching manual roster and preserves editorial HTML', () => {
  const source = '<ul><li><a href="/people/ruslan-belyi">Руслан Белый</a>* – капитан</li><li>Игорь Давыдов – руководитель</li></ul><p>В основном составе играло 18 человек. <a href="/shows/other">История</a></p>';
  const members = { current: [
    { person_name: 'Руслан Белый', source_ref: 'roster', person: { slug: 'ruslan-belyi' } },
    { person_name: 'Игорь Давыдов', source_ref: 'roster', person: null },
  ], former: [] };
  const doc = new DOMParser().parseFromString(rosterHtml(source, members, 'roster'), 'text/html');
  expect([...doc.querySelectorAll('.team-roster-marker')].map(marker => marker.textContent)).toEqual(['', '○']);
  expect(doc.querySelector('a').getAttribute('href')).toBe('/people/ruslan-belyi');
  expect(doc.querySelector('li').textContent).toBe('Руслан Белый* – капитан');
  expect(doc.querySelector('p').outerHTML).toBe('<p>В основном составе играло 18 человек. <a href="/shows/other">История</a></p>');
  expect(rosterHtml(source, members, 'another-module')).toBe(source);
});

test('marks recognized div and paragraph roster entries while keeping prose untouched', () => {
  const source = '<div><a href="/people/shestakov">Андрей Шестаков</a> – фронтмен</div><div>Илья Мисюра (Марат)</div><p>Александр Бабушкин – руководитель</p><p>После сезона команда участвовала в фестивале.</p>';
  const members = { current: ['Андрей Шестаков', 'Илья Мисюра', 'Александр Бабушкин'].map((person_name, i) => ({
    source_ref: 'roster', person_name, person: i === 0 ? { slug: 'shestakov' } : null,
  })) };
  const doc = new DOMParser().parseFromString(rosterHtml(source, members, 'roster'), 'text/html');
  expect([...doc.querySelectorAll('.team-roster-entry')].map(row => row.textContent)).toEqual([
    'Андрей Шестаков – фронтмен', '○Илья Мисюра (Марат)', '○Александр Бабушкин – руководитель',
  ]);
  expect(doc.body.lastElementChild.outerHTML).toBe('<p>После сезона команда участвовала в фестивале.</p>');
  expect(rosterHtml(source, { current: [], former: [] }, 'roster')).toBe(source);
});

test('mixed bare and TipTap paragraph list items have one marker column and preserve nested notes', () => {
  const source = '<ul><li>Иван Иванов</li><li><p>Игорь Давыдов – руководитель</p><p>Редакторское пояснение.</p><ul><li>Вложенная заметка</li></ul></li></ul>';
  const module = { id: 'roster', type: 'text_block', data: { title: 'Состав команды', content: source } };
  const rosterMembers = {
    current: ['Иван Иванов', 'Игорь Давыдов'].map((person_name) => ({ person_name, source_ref: 'roster' })),
    roster_blocks: [{ module_id: 'roster', complete: false }],
  };
  const host = document.createElement('div');
  host.className = 'hp-p4';
  host.innerHTML = renderToStaticMarkup(<ModuleRenderer module={module} rosterMembers={rosterMembers} />);
  // Базовые правила сайта должны перекрываться и для внешнего li редактора TipTap.
  const prose = document.createElement('style');
  const rosterStyles = readFileSync(path.join(__dirname, '../../design-p4/TeamProfile.css'), 'utf8').split('\n').filter(line => line.includes('.team-roster-text')).join('\n');
  prose.textContent = '.hp-team-prose ul > li { display: list-item; list-style-type: disc; padding-left: .5em; }' + rosterStyles;
  document.head.appendChild(prose);
  document.body.appendChild(host);
  try {
    const rows = [...host.querySelector('.team-roster-text > ul').children];
    expect(rows[0].classList.contains('team-roster-entry')).toBe(true);
    expect(rows[1].classList.contains('team-roster-owner')).toBe(true);
    expect(rows.map((row) => getComputedStyle(row).paddingLeft)).toEqual(['0px', '0px']);
    expect(rows.map((row) => getComputedStyle(row).listStyleType)).toEqual(['none', 'none']);
    expect(rows.map((row) => row.querySelectorAll('.team-roster-marker').length)).toEqual([1, 1]);
    expect(rows[1].querySelectorAll(':scope > p')).toHaveLength(2);
    expect(rows[1].querySelector('ul').outerHTML).toBe('<ul><li>Вложенная заметка</li></ul>');
    expect(rows[1].querySelectorAll('p')[1].textContent).toBe('Редакторское пояснение.');
  } finally {
    host.remove();
    prose.remove();
  }
});

test('links only a confirmed leading roster name when the legacy list had plain text', () => {
  const source = '<ul><li>Максим Еремкин – участник, <a href="/people/other">другой человек</a></li><li><strong>Анастасия Фролова</strong>*</li><li>Анна Ефанова</li><li>Нет страницы</li></ul>';
  const members = { current: [
    ...[['Максим Еремкин', 'maksim-eremkin'], ['Анастасия Фролова', 'anastasiya-frolova'], ['Анна Ефанова', 'anna-efanova']].map(([person_name, slug]) => ({ person_name, person: { slug }, source_ref: 'roster' })),
    { person_name: 'Нет страницы', person: null, source_ref: 'roster' },
  ] };
  const doc = new DOMParser().parseFromString(rosterHtml(source, members, 'roster'), 'text/html');
  const rows = [...doc.querySelectorAll('li')];
  expect(rows.map(row => row.querySelector('.team-roster-marker').textContent)).toEqual(['', '', '', '○']);
  expect(rows[0].querySelector('a[href="/people/maksim-eremkin"]').textContent).toBe('Максим Еремкин');
  expect(rows[0].querySelector('a[href="/people/other"]').outerHTML).toBe('<a href="/people/other">другой человек</a>');
  expect(rows[1].querySelector('a[href="/people/anastasiya-frolova"]').textContent).toBe('Анастасия Фролова');
  expect(rows[1].querySelector('strong').textContent).toBe('Анастасия Фролова');
  expect(rows[1].textContent).toBe('Анастасия Фролова*');
  expect(rows[2].querySelector('a[href="/people/anna-efanova"]').textContent).toBe('Анна Ефанова');
});

test.each([
  ['rejected', { person_link_disabled: true, person: null }, null],
  ['relinked', { person: { slug: 'chosen-person' } }, '/people/chosen-person'],
  ['archived', { person_id: 'archived-person', person: null }, null],
])('a rich show roster follows the %s public person link and keeps its editorial note', (_state, fields, expectedHref) => {
  const source = '<ul><li><a href="/people/old-person"><strong>Николай Михеев</strong></a> (команда КВН <a href="/kvn/teams/vizit">«ВиZиТ»</a>)</li></ul>';
  const members = { current: [{ person_name: 'Николай Михеев', source_ref: 'teams', roster_section: 'teams', ...fields }] };
  const doc = new DOMParser().parseFromString(rosterHtml(source, members, 'teams'), 'text/html');
  expect(doc.querySelector('a[href="/people/old-person"]')).toBeNull();
  expect(doc.querySelector('strong').textContent).toBe('Николай Михеев');
  expect(doc.querySelector('a[href="/kvn/teams/vizit"]').outerHTML).toBe('<a href="/kvn/teams/vizit">«ВиZиТ»</a>');
  const personLinks = doc.querySelectorAll('a[href^="/people/"]');
  expect(personLinks).toHaveLength(expectedHref ? 1 : 0);
  if (expectedHref) expect(personLinks[0].getAttribute('href')).toBe(expectedHref);
});

test('reserves the same marker column and shows a hollow circle only without a person page', () => {
  const html = renderToStaticMarkup(<MemoryRouter><TeamRoster members={{
    current: [
      { _id: 'linked', person_name: 'Анна', person: { slug: 'anna', name: 'Анна' }, roles: ['капитан'] },
      { _id: 'unlinked', person_name: 'Иван', roles: [] },
    ],
    former: [{ _id: 'former', person_name: 'Бывший участник', roles: [] }],
  }} /></MemoryRouter>);
  const doc = new DOMParser().parseFromString(html, 'text/html');
  const rows = [...doc.querySelectorAll('li')];
  expect(rows).toHaveLength(3);
  expect(rows.every(row => row.classList.contains('grid'))).toBe(true);
  expect(rows.map(row => row.querySelector('[aria-hidden="true"]').textContent)).toEqual(['', '○', '○']);
  expect(rows[0].textContent).toContain('капитан');
  expect(rows[2].textContent).toContain('Бывший участник');
});
