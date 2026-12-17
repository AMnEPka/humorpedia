/** @jest-environment jsdom */

import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server.node';
import { MemoryRouter } from 'react-router-dom';
import { KvnLeagueCard, LeagueSeasonsPage, leagueSeasonSummary } from './SectionDetailPage';

jest.mock('../utils/api', () => ({ __esModule: true, default: {}, publicApi: {} }));
jest.mock('../utils/teamStorage', () => ({ teamStorage: {} }));

const seasons = [{
  status: 'published', id: 'season-2020', slug: 'vl-2020', full_path: 'kvn/vl-kvn/vl-2020',
  season_data: { year: 2020, winners: ['Команда-чемпион'] },
}];

const renderLeague = (modules) => renderToStaticMarkup(
  <MemoryRouter>
    <LeagueSeasonsPage section={{ modules }} seasons={seasons} leagueSlug="vl-kvn" />
  </MemoryRouter>
);

test.each(['first_league_champions', 'vl_league_champions'])(
  'league respects hidden %s marker without restoring it through the automatic fallback', (type) => {
    const html = renderLeague([
      { id: 'hidden', type, visible: false, title: 'Скрытая таблица', data: {} },
      { id: 'intro', type: 'text_block', data: { content: '<b>Описание лиги</b>' } },
    ]);
    expect(html).not.toContain('Скрытая таблица');
    expect(html).not.toContain('<table');
    expect(html).toContain('<b>Описание лиги</b>');
    expect(html).toContain('Все сезоны');
  }
);

test('a hidden legacy text champions marker also suppresses the automatic table', () => {
  const html = renderLeague([
    { id: 'legacy', type: 'text_block', visible: false, data: { title: 'Чемпионы', content: '<p>Скрытый текст</p>' } },
  ]);
  expect(html).not.toContain('<table');
  expect(html).not.toContain('Скрытый текст');
});

test('a league without a champions marker retains its automatic champions table', () => {
  const html = renderLeague([]);
  expect(html).toContain('<table');
  expect(html).toContain('Команда-чемпион');
  expect(html).toContain('Чемпионы Высшей лиги КВН');
});

test('Высшая лига показывает последнюю страницу сезона первой, даже пока чемпион не определён', () => {
  const archive = [
    ...seasons,
    { status: 'published', id: 'latest', slug: 'vl-2026', full_path: 'kvn/vl-kvn/vl-2026', season_data: { year: 2026, winners: [] } },
    { status: 'published', id: 'previous', slug: 'vl-2025', season_data: { year: 2025, winners: ['Чемпион 2025'] } },
  ];
  const html = renderToStaticMarkup(<MemoryRouter>
    <LeagueSeasonsPage section={{ modules: [] }} seasons={archive} leagueSlug="vl-kvn" />
  </MemoryRouter>);
  const table = html.slice(html.indexOf('<tbody'), html.indexOf('</tbody>'));
  const seasonLinks = [...table.matchAll(/href="(\/kvn\/vl-kvn\/[^"]+)"[^>]*>([^<]+)<\/a>/g)];
  expect(seasonLinks.map(match => match.slice(1))).toEqual([
    ['/kvn/vl-kvn/vl-2026', 'Сезон 2026'],
    ['/kvn/vl-kvn/vl-2025', 'Сезон 2025'],
    ['/kvn/vl-kvn/vl-2020', 'Сезон 2020'],
  ]);
});

test('a visible champions marker controls its title and position among content modules', () => {
  const html = renderLeague([
    { id: 'after', type: 'quote', order: 3, data: { text: 'После чемпионов' } },
    { id: 'champions', type: 'vl_league_champions', order: 2, title: 'Победители турнира', data: {} },
    { id: 'before', type: 'text_block', order: 1, data: { content: '<b>Перед чемпионами</b>' } },
  ]);
  expect(html).toContain('Победители турнира');
  expect(html).toContain('Команда-чемпион');
  expect(html.indexOf('Перед чемпионами')).toBeLessThan(html.indexOf('Победители турнира'));
  expect(html.indexOf('Победители турнира')).toBeLessThan(html.indexOf('После чемпионов'));
  expect((html.match(/<table/g) || []).length).toBe(1);
});

test('последний опубликованный сезон отделён от последнего подтверждённого чемпионства', () => {
  const previous = Object.freeze({ status: 'published', slug: 'ml-2025', full_path: 'kvn/ml-kvn/ml-2025',
    season_data: { year: '2025', winners: [
      { name: 'Знак качества', slug: 'quality', city: '' }, { name: 'Не суть', slug: 'essence' },
    ] }, team_data: { quality: { name: 'Новое название', city: 'Новый город' } },
  });
  const archive = Object.freeze([
    previous,
    { status: 'draft', slug: 'ml-2028', season_data: { year: 2028, winners: ['Черновой чемпион'] } },
    { status: 'published', slug: 'ml-2026', full_path: '/kvn/ml-kvn/ml-2026', season_data: { year: 2026, winners: [] } },
    { status: 'archived', slug: 'ml-2029', season_data: { year: 2029, winners: ['Архивный чемпион'] } },
  ]);
  const summary = leagueSeasonSummary(archive, 'ml-kvn');
  expect(summary.latestSeason).toEqual({ year: 2026, href: '/kvn/ml-kvn/ml-2026' });
  expect(summary.championYear).toBe(2025);
  expect(summary.championSeasonHref).toBe('/kvn/ml-kvn/ml-2025');
  expect(summary.champions.map(winner => winner.name)).toEqual(['Знак качества', 'Не суть']);
  const html = renderToStaticMarkup(<MemoryRouter><KvnLeagueCard card={{
    title: 'Международная лига', href: '/kvn/ml-kvn', ...summary,
  }} /></MemoryRouter>);
  expect(html).toContain('Последний опубликованный сезон');
  expect(html).toContain('Чемпионы');
  expect(html).toContain('href="/kvn/ml-kvn/ml-2026"');
  expect(html).toContain('href="/kvn/ml-kvn/ml-2025"');
  expect(html).toContain('href="/kvn/teams/quality"');
  expect(html).toContain('href="/kvn/teams/essence"');
  expect(html).not.toContain('Новое название');
  expect(html).not.toContain('Новый город');
  expect(archive[0]).toBe(previous);
});

test('опубликованный сезон без winners не назначает чемпиона по году или итоговым баллам', () => {
  const summary = leagueSeasonSummary([{ status: 'published', slug: 'vl-2030', season_data: {
    year: 2030, winners: [], stages: [{ name: 'Финал', games: [{ teams: [{ team_name: 'Лидер', place: 1, total: 100 }] }] }],
  } }], 'vl-kvn');
  expect(summary.latestSeason.year).toBe(2030);
  expect(summary.champions).toEqual([]);
  expect(summary.championYear).toBeNull();
});

test('если winner хранит один slug, сезонное имя из финала важнее текущей карточки', () => {
  const summary = leagueSeasonSummary([{ status: 'published', slug: 'vl-2025', team_data: {
    negoden: { name: 'Титаны', city: 'Новый город' },
  }, season_data: { year: 2025, winners: [{ slug: 'negoden' }], stages: [{ name: 'Финал', games: [{ teams: [
    { team_slug: 'negoden', team_name: 'Негоден', city: 'Санкт-Петербург' },
  ] }] }] } }], 'vl-kvn');
  expect(summary.champions).toEqual([{ slug: 'negoden', name: 'Негоден (Санкт-Петербург)' }]);
});

test('таблица чемпионов сохраняет сезонное имя, всех со-чемпионов и не включает черновики', () => {
  const html = renderToStaticMarkup(<MemoryRouter><LeagueSeasonsPage section={{ modules: [] }} leagueSlug="premier-liga" seasons={[
    { status: 'draft', slug: 'pl-2027', season_data: { year: 2027, winners: ['Черновик'] } },
    { status: 'published', slug: 'pl-2026', season_data: { year: 2026, winners: [
      { name: 'Место действия', slug: 'oleg' }, { name: 'Самая грустная рок-группа', slug: 'rock' },
    ] }, team_data: { oleg: { name: 'Старое текущее имя' } } },
  ]} /></MemoryRouter>);
  expect(html).toContain('Место действия');
  expect(html).toContain('Самая грустная рок-группа');
  expect(html).not.toContain('Старое текущее имя');
  expect(html).not.toContain('Черновик');
  expect(html).not.toContain('2027');
});

test('существующая голая таблица чемпионов не дублируется автоматическим блоком', () => {
  const html = renderLeague([_staticChampions()]);
  expect((html.match(/<table/g) || []).length).toBe(1);
  expect(html).toContain('Историческая команда');
  expect(html).not.toContain('Команда-чемпион');
});

function _staticChampions() {
  return { type: 'text_block', data: { content: '<table><tbody><tr><th>Чемпионы</th><th>Сезон</th></tr><tr><td>Историческая команда</td><td><a href="/kvn/vl-kvn/vl-2020">2020</a></td></tr></tbody></table>' } };
}
