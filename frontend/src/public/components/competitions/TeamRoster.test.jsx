import { readFileSync } from 'node:fs';
import path from 'node:path';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';

jest.mock('../../utils/api', () => ({ __esModule: true, default: {}, publicApi: {} }));

import TeamRoster, { rosterHtml } from './TeamRoster';
import { ModuleRenderer } from '../../pages/TeamDetailPage';
import { TeamMemberList } from '../../design-p4/TeamProfile';
import { rosterPortraitUrl } from './RosterPortrait';

test('a placeholder person portrait does not hide a real fallback member photo', () => {
  expect(rosterPortraitUrl({ person: { photo: '/media/imported/images/pattern/1.jpg' }, photo: { url: '/media/fallback.jpg' } })).toBe('/media/fallback.jpg');
  expect(rosterPortraitUrl({ person: { photo: '/media/imported/images/pattern-1.jpg' } })).toBeNull();
});

test.each(['', '<div>'])('roster grouping preserves unwrapped explanations in source order %s', (wrapper) => {
  const source = wrapper + '<p>Иван Иванов</p>Редакторское пояснение<p>Пётр Петров</p>' + (wrapper ? '</div>' : '');
  const members = { current: ['Иван Иванов', 'Пётр Петров'].map(person_name => ({ person_name, source_ref: 'roster' })) };
  const doc = new DOMParser().parseFromString(rosterHtml(source, members, 'roster'), 'text/html');
  expect(doc.body.textContent).toBe('Иван ИвановРедакторское пояснениеПётр Петров');
  if (wrapper) {
    expect(doc.querySelector('.hp-team-roster-grid > .team-roster-note').textContent).toBe('Редакторское пояснение');
  }
});

test('structured roster reserves a photo-sized empty circle for missing, placeholder and failed portraits', async () => {
  const host = document.createElement('div');
  document.body.appendChild(host);
  const root = createRoot(host);
  const members = [
    { person_name: 'Наталья Меграбян', person: { slug: 'natalya', photo: '/media/natalya.jpg' } },
    { person_name: 'Без фото', person: { slug: 'no-photo' } },
    { person_name: 'Заглушка', person: { slug: 'placeholder', photo: '/media/imported/images/pattern/1.jpg' } },
    { person_name: 'Без страницы' },
  ];
  try {
    await act(async () => root.render(<MemoryRouter><TeamMemberList members={members} /></MemoryRouter>));
    const markers = [...host.querySelectorAll('.hp-team-member-marker')];
    expect(markers).toHaveLength(4);
    expect(markers.map(marker => marker.textContent)).toEqual(['', '', '', '']);
    expect(host.querySelectorAll('img')).toHaveLength(1);
    const portrait = host.querySelector('img');
    expect(portrait.width).toBe(36);
    expect(portrait.height).toBe(36);
    await act(async () => portrait.dispatchEvent(new Event('error')));
    expect(portrait.hidden).toBe(true);
    await act(async () => root.render(<MemoryRouter><TeamMemberList members={[
      { ...members[0], person: { ...members[0].person, photo: '/media/natalya-new.jpg' } }, ...members.slice(1),
    ]} /></MemoryRouter>));
    expect(host.querySelector('img').hidden).toBe(false);
    expect(host.querySelector('img').getAttribute('src')).toBe('/media/natalya-new.jpg');
    expect(host.querySelector('a[href="/people/natalya"]').textContent).toBe('Наталья Меграбян');
  } finally {
    await act(async () => root.unmount());
    host.remove();
  }
});

test('mixed roster uses the same portraits and keeps prose outside the two-column groups', () => {
  const source = '<p>Анна Ефанова</p><p>Без фото</p><p>Редакторское пояснение <a href="/shows/other">ссылка</a>.</p>'
    + '<ul><li><p>Заглушка</p></li><li>Бывший участник</li></ul>';
  const members = { current: [
    { person_name: 'Анна Ефанова', source_ref: 'roster', person: { slug: 'anna', photo: '/media/anna.jpg' } },
    { person_name: 'Без фото', source_ref: 'roster' },
    { person_name: 'Заглушка', source_ref: 'roster', person: { slug: 'placeholder', photo: '/media/imported/images/pattern/2.jpg' } },
  ], former: [{ person_name: 'Бывший участник', source_ref: 'roster' }] };
  const doc = new DOMParser().parseFromString(rosterHtml(source, members, 'roster'), 'text/html');
  expect(doc.querySelectorAll('.hp-team-member-marker')).toHaveLength(4);
  expect(doc.querySelectorAll('.hp-team-member-photo')).toHaveLength(1);
  expect(doc.querySelector('a[href="/people/anna"]')).not.toBeNull();
  expect(doc.body.children[0].classList.contains('hp-team-roster-grid')).toBe(true);
  expect(doc.body.children[1].outerHTML).toBe('<p>Редакторское пояснение <a href="/shows/other">ссылка</a>.</p>');
  expect(doc.body.children[2].classList.contains('hp-team-roster-grid')).toBe(true);
  expect([...doc.querySelectorAll('.team-roster-member')].map(row => row.textContent)).toEqual([
    'Анна Ефанова', 'Без фото', 'Заглушка', 'Бывший участник',
  ]);
});

test('manual HTML portrait errors reveal the same empty circle without changing its links', async () => {
  const host = document.createElement('div');
  document.body.appendChild(host);
  const root = createRoot(host);
  const module = { id: 'roster', type: 'text_block', data: { content: '<p>Наталья Меграбян — капитан</p><p>Пояснение</p>' } };
  const members = { current: [{ person_name: 'Наталья Меграбян', source_ref: 'roster', person: { slug: 'natalya', photo: '/media/natalya.jpg' } }], roster_blocks: [{ module_id: 'roster' }] };
  try {
    await act(async () => root.render(<ModuleRenderer module={module} rosterMembers={members} />));
    const portrait = host.querySelector('img');
    expect(portrait).not.toBeNull();
    await act(async () => portrait.dispatchEvent(new Event('error')));
    expect(portrait.hidden).toBe(true);
    expect(host.querySelector('a[href="/people/natalya"]').textContent).toBe('Наталья Меграбян');
    expect(host.textContent).toContain('Пояснение');
  } finally {
    await act(async () => root.unmount());
    host.remove();
  }
});

test('shared roster styles keep a 36px outer diameter and switch both grids to one phone column', () => {
  const style = document.createElement('style');
  style.textContent = readFileSync(path.join(__dirname, '../../design-p4/TeamProfile.css'), 'utf8');
  const host = document.createElement('div');
  host.className = 'hp-p4';
  host.innerHTML = '<div class="hp-team-profile-page">'
    + renderToStaticMarkup(<MemoryRouter><TeamMemberList members={[
      { person_name: 'Наталья', person: { photo: '/media/natalya.jpg' } }, { person_name: 'Без фото' },
    ]} /></MemoryRouter>)
    + '<div class="team-roster-text">'
    + rosterHtml('<div><p>Иван Иванов</p>Пояснение<p>Пётр Петров</p></div>', {
      current: ['Иван Иванов', 'Пётр Петров'].map(person_name => ({ person_name, source_ref: 'roster' })),
    }, 'roster') + '</div></div>';
  const phone = document.createElement('style');
  document.head.appendChild(style);
  document.body.appendChild(host);
  try {
    const grids = [...host.querySelectorAll('.hp-team-roster, .hp-team-roster-grid')];
    expect(grids.map(grid => getComputedStyle(grid).gridTemplateColumns)).toEqual([
      'repeat(2, minmax(0, 1fr))', 'repeat(2, minmax(0, 1fr))',
    ]);
    expect([...host.querySelectorAll('.hp-team-member-marker')].map(marker => {
      const css = getComputedStyle(marker);
      return [css.width, css.height, css.boxSizing, css.borderRadius, css.boxShadow];
    })).toEqual(Array(4).fill(['36px', '36px', 'border-box', '50%', 'inset 0 0 0 1px currentColor']));
    expect(getComputedStyle(host.querySelector('img')).width).toBe('36px');
    expect(getComputedStyle(host.querySelector('img')).height).toBe('36px');
    expect(getComputedStyle(host.querySelector('.team-roster-note')).gridColumn).toBe('1 / -1');
    // JSDOM не меняет viewport; применяем телефонную ветку реального CSS через CSSOM.
    phone.textContent = [...style.sheet.cssRules]
      .filter(rule => rule.media?.mediaText === '(max-width: 680px)')
      .flatMap(rule => [...rule.cssRules].map(child => child.cssText)).join('\n');
    document.head.appendChild(phone);
    expect(grids.map(grid => getComputedStyle(grid).gridTemplateColumns)).toEqual([
      'minmax(0, 1fr)', 'minmax(0, 1fr)',
    ]);
  } finally {
    host.remove();
    style.remove();
    phone.remove();
  }
});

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
  expect(doc.querySelector('.team-roster-entry').textContent).toBe('Игорь Давыдов – руководитель');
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
  expect([...doc.querySelectorAll('.team-roster-marker')].map(marker => marker.textContent)).toEqual(['', '']);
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
    'Андрей Шестаков – фронтмен', 'Илья Мисюра (Марат)', 'Александр Бабушкин – руководитель',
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
  expect(rows.map(row => row.querySelector('.team-roster-marker').textContent)).toEqual(['', '', '', '']);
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
  ['rejected in KVN', { roster_section: undefined, matched_by: 'manual', person_link_disabled: true, person: null }, null],
  ['relinked in KVN', { roster_section: undefined, matched_by: 'manual', person: { slug: 'chosen-person' } }, '/people/chosen-person'],
])('a rich roster follows the %s public person link and keeps its editorial note', (_state, fields, expectedHref) => {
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
