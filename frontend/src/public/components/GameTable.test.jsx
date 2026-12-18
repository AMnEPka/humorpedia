/** @jest-environment jsdom */
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { GameTable } from './GameTable';

jest.mock('react-router-dom', () => ({ Link: ({ to, children, ...props }) => <a href={to} {...props}>{children}</a> }));
jest.mock('../utils/api', () => ({}));
jest.mock('../utils/teamStorage', () => ({ teamStorage: { getTeams: jest.fn(() => ({})) } }));

test('публичная таблица сортируется по числовому месту, сохраняет ничьи и не изменяет данные', () => {
  const teams = Object.freeze([
    Object.freeze({ team_name: 'Десятая', place: '10', total: 3 }),
    Object.freeze({ team_name: 'Без места', place: null, total: 10 }),
    Object.freeze({ team_name: 'Вторая А', place: '2', total: 5 }),
    Object.freeze({ team_name: 'Первая', team_slug: 'first', place: 1, total: 6, passed: true }),
    Object.freeze({ team_name: 'Вторая Б', place: 2, total: 5, is_additional: true, passed: true }),
    Object.freeze({ team_name: 'Пустое место', place: '', total: null }),
  ]);
  const html = renderToStaticMarkup(<GameTable game={{ name: 'Игра', teams }}
    stageName="1/4 финала" teamData={{ first: { name: 'Первая' } }} />);
  const expected = ['Первая', 'Вторая А', 'Вторая Б', 'Десятая', 'Без места', 'Пустое место'];
  expected.slice(1).forEach((name, index) => {
    expect(html.indexOf(expected[index])).toBeLessThan(html.indexOf(name));
  });
  expect(html).toContain('/kvn/teams/first');
  expect(html).toContain('Добор');
  expect(html.match(/>—<\/td>/g)).toHaveLength(2);
  expect(teams[0].team_name).toBe('Десятая');
});

test('обычная и отменённая игра используют единые русские подписи стадий', () => {
  expect(renderToStaticMarkup(<GameTable game={{ name: 'Третий четвертьфинал' }} />)).toContain('Третья 1/4 финала');
  expect(renderToStaticMarkup(<GameTable game={{ name: 'Четвертая 1/8 финала', is_cancelled: true }} />)).toContain('Четвёртая 1/8 финала');
});

test.each([false, true])('примечание относится к своей игре и выводится один раз (compact=%s)', compact => {
  const notes = '«Ещё» разделили второе место; в эфирном протоколе указан третий номер.';
  const html = renderToStaticMarkup(<GameTable game={{ name: 'Первая 1/2 финала', notes }} compact={compact} />);
  expect(html.split(notes)).toHaveLength(2);
  expect(html).toContain('Примечание к игре');
});

test('пустые примечания не добавляют блок, а обычный текст экранируется', () => {
  for (const notes of [undefined, null, '', '  \n  ']) {
    expect(renderToStaticMarkup(<GameTable game={{ name: 'Игра', notes }} />)).not.toContain('Примечание к игре');
  }
  const html = renderToStaticMarkup(<GameTable game={{ name: 'Игра', notes: 'Счёт < 20 & > 10' }} />);
  expect(html).toContain('Счёт &lt; 20 &amp; &gt; 10');
});

test('ссылки и разметка примечания сохраняются после санитизации', () => {
  const notes = '<p>Ничья <strong>18,0</strong>. <a href="https://kvn.ru/news/123" onclick="alert(1)">Протокол</a><a href="javascript:alert(1)">Опасная ссылка</a><img src="x" onerror="alert(1)" /><script>alert(1)</script></p>';
  const html = renderToStaticMarkup(<GameTable game={{ name: 'Игра', notes }} compact />);
  expect(html).toContain('<strong>18,0</strong>');
  expect(html).toContain('href="https://kvn.ru/news/123"');
  expect(html).not.toMatch(/onclick|onerror|javascript:|<script/i);
});

test('импортированное жюри не дублируется, а содержательный хвост примечания остаётся', () => {
  const jury = ['Иван Иванов', 'Пётр Петров'];
  for (const notes of ['Жюри: Иван Иванов, Пётр Петров', 'Члены жюри: Иван Иванов и Пётр Петров*.']) {
    const html = renderToStaticMarkup(<GameTable game={{ name: 'Игра', jury, notes }} />);
    expect(html).not.toContain('Примечание к игре');
    expect(html.split('Иван Иванов')).toHaveLength(2);
  }
  const html = renderToStaticMarkup(<GameTable game={{ name: 'Игра', jury, notes: 'Жюри: Иван Иванов, Пётр Петров\nКоманды разделили второе место.' }} />);
  expect(html).toContain('Команды разделили второе место.');
  expect(html.split('Иван Иванов')).toHaveLength(2);
  expect(renderToStaticMarkup(<GameTable game={{ name: 'Игра', notes: 'Жюри: Иван Иванов' }} />)).toContain('Примечание к игре');
  const withExplanation = renderToStaticMarkup(<GameTable game={{ name: 'Игра', jury, notes: 'Жюри: Иван Иванов. Решением жюри команды разделили второе место.' }} />);
  expect(withExplanation).toContain('Решением жюри команды разделили второе место.');
});

test('различающиеся списки жюри финала ВЛ-2020 сохраняются в примечании', () => {
  const jury = ['Вячеслав Муругов', 'Дмитрий Нагиев', 'Татьяна Навка', 'Константин Эрнст', 'Пелагея', 'Валдис Пельш'];
  const notes = 'Жюри: Максим Ликсутов, Вячеслав Муругов, Пелагея, Валдис Пельш, Дмитрий Хрусталёв';
  const html = renderToStaticMarkup(<GameTable game={{ name: 'Финал', jury, notes }} />);
  expect(html).toContain(notes);
  expect(html).toContain('Примечание к игре');
});

test('полные имена и одиночные фамилии скрываются только при однозначном совпадении всего списка', () => {
  const same = renderToStaticMarkup(<GameTable game={{ name: 'Игра', jury: ['Иванов', 'Пётр Петров'], notes: 'Жюри: Иван Иванов и Петр Петров*.' }} />);
  expect(same).not.toContain('Примечание к игре');
  for (const game of [
    { jury: ['Иван Иванов', 'Пётр Иванов'], notes: 'Жюри: Иванов, Пётр Иванов' },
    { jury: ['Иван Иванов'], notes: 'Жюри: Пётр Иванов' },
    { jury: ['Иван Иванов', 'Пётр Петров'], notes: 'Жюри: Иван Иванов,' },
    { jury: ['Иван Иванов'], notes: 'Жюри: Иван Иванов (Shaman)' },
  ]) {
    const html = renderToStaticMarkup(<GameTable game={{ name: 'Игра', ...game }} />);
    expect(html).toContain(game.notes);
    expect(html).toContain('Примечание к игре');
  }
});

test.each([false, true])('финал с одними итогами сохраняет ничью без оценок по конкурсам (compact=%s)', compact => {
  const html = renderToStaticMarkup(<GameTable compact={compact} stageName="Финал" game={{ name: 'Финал', contests: [], teams: [
    { team_name: 'Место действия', place: 1, total: 19, is_winner: true },
    { team_name: 'Самая грустная рок-группа', place: 1, total: 19, is_winner: true },
    { team_name: 'Команда без оценки', place: 3, total: null },
  ] }} />);
  expect(html).toContain('Место действия');
  expect(html).toContain('Самая грустная рок-группа');
  expect(html.match(/>19<\/td>/g)).toHaveLength(2);
  expect(html).not.toContain('Приветствие');
  expect(html).not.toContain('Разминка');
  expect(html.match(/>—<\/td>/g)).toBeNull();
  expect(html).toContain('>-</td>');
});

test('passed или первое место без is_winner не назначают чемпиона финала', () => {
  const html = renderToStaticMarkup(<GameTable stageName="Финал" game={{ name: 'Финал', teams: [
    { team_name: 'Не объявлен победителем', place: 1, total: 99, passed: true },
  ] }} />);
  expect(html).toContain('Финалист');
  expect(html).not.toContain('Чемпион');
});

test('пустые оценки не превращаются в нули, а явный ноль сохраняется', () => {
  const html = renderToStaticMarkup(<GameTable stageName="Финал" game={{ name: 'Финал', contests: ['Приветствие'], teams: [
    { team_name: 'Пусто', total: '', scores: { Приветствие: null } },
    { team_name: 'Ноль', total: 0, scores: { Приветствие: '' } },
  ] }} />);
  expect(html.match(/>0<\/td>/g)).toHaveLength(1);
  expect(html.match(/>-<\/td>/g)).toHaveLength(3);
});
