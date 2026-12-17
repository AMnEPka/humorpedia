/** @jest-environment node */
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import SeasonDetailPage from './SeasonDetailPage';
import { useDesignPilot } from '../design-p4/DesignPilot';

jest.mock('react-router-dom', () => ({
  Link: ({ to, children, ...props }) => <a href={to} {...props}>{children}</a>,
  useLocation: () => ({ pathname: '/kvn/vl-kvn/vl-2026' }),
  useNavigate: () => jest.fn(),
}));
jest.mock('../utils/api', () => ({}));
jest.mock('../utils/teamStorage', () => ({ teamStorage: { getTeams: jest.fn(() => ({})) } }));
jest.mock('../design-p4/DesignPilot', () => ({ useDesignPilot: jest.fn() }));
beforeEach(() => useDesignPilot.mockReturnValue({ enabled: false }));

test('в заявке, протоколе и победителях ссылка ведёт только на существующую карточку', () => {
  const teams = [{ name: 'ИНЭКА', slug: 'ineka2' }, { name: 'Союз', slug: 'soyuz' }];
  const season = {
    title: 'Первая лига', team_data: { soyuz: { name: 'Союз' } },
    season_data: { all_teams: teams, winners: teams, stages: [{ name: 'Финал', games: [
      { name: 'Игра', teams: teams.map(team => ({ team_name: team.name, team_slug: team.slug })) },
    ] }] },
  };
  const html = renderToStaticMarkup(<SeasonDetailPage seasonData={season} />);
  expect(html.match(/ИНЭКА/g)).toHaveLength(3);
  expect(html).not.toContain('href="/kvn/teams/ineka2"');
  expect(html.match(/href="\/kvn\/teams\/soyuz"/g)).toHaveLength(3);
});

test('страница сезона показывает факты и места, скрывая редакционные заметки', () => {
  const privateNote = 'Состав финала не подтверждён; passed оставлен false';
  const season = {
    title: 'Высшая лига 2026',
    protocol_game_ids: [['canonical-protocol']],
    season_data: {
      year: 2026,
      editorial_notes: privateNote,
      stages: [{
        name: 'Полуфинал',
        additional_teams: ['Леон Киллер'],
        additional_notes: 'Леон Киллер добран в финал.',
        games: [{ name: 'Игра', teams: [
          { team_name: 'Вторая команда', place: 2, total: 20 },
          { team_name: 'Первая команда', place: 1, total: 21 },
        ] }],
      }],
    },
  };
  const html = renderToStaticMarkup(<SeasonDetailPage seasonData={season} />);
  expect(html).toContain('Леон Киллер добран в финал.');
  expect(html).not.toContain(privateNote);
  expect(html).not.toContain('passed');
  expect(html.indexOf('Первая команда')).toBeLessThan(html.indexOf('Вторая команда'));
  expect(html).toContain('id="game-canonical-protocol"');
});

test('П4 выводит счёт чемпиона из финала и оставляет раскрытым только финал', () => {
  useDesignPilot.mockReturnValue({ enabled: true });
  const season = { title: 'Сезон 2026', season_data: {
    year: 2026,
    prev_season: 'vl-2025',
    next_season: 'vl-2027',
    winners: [{ name: 'Союз', slug: 'soyuz', city: 'Тюмень' }],
    stages: [
      { name: 'Полуфинал', games: [{ name: 'Первая игра', teams: [] }] },
      { name: 'Финал', games: [{ name: 'Финал', date: '2026-12-30', teams: [
        { team_name: 'Союз', team_slug: 'soyuz', place: 1, total: 23.5, is_winner: true },
      ] }] },
    ],
  } };
  const html = renderToStaticMarkup(<SeasonDetailPage seasonData={season} />);
  expect(html).toContain('Тюмень · 23,5 балла в финале');
  expect(html).toContain('href="#final"');
  expect(html).toContain('Сведения о сезоне');
  expect(html.match(/<details[^>]* open=""/g)).toHaveLength(1);
  expect(html).toContain('30 декабря');
  const navigation = html.match(/<nav[^>]*aria-label="Соседние сезоны"[^>]*>.*?<\/nav>/u)?.[0];
  expect(navigation).toContain('href="/kvn/vl-kvn/vl-2025"');
  expect(navigation).toContain('href="/kvn/vl-kvn/vl-2027"');
  expect(html.indexOf(navigation)).toBeGreaterThan(html.indexOf('id="p4-season-winners"'));
  expect(html.indexOf(navigation)).toBeLessThan(html.indexOf('id="season-stage-1"'));
  expect(html).not.toContain('id="p4-season-about"');
});

test('П4 сохраняет обоих чемпионов, сезонные имена и итог без отсутствующих конкурсных оценок', () => {
  useDesignPilot.mockReturnValue({ enabled: true });
  const season = { title: 'Сезон 2026', team_data: {
    oleg: { name: 'Текущее имя', city: 'Другой город' }, rock: { name: 'Другое имя' },
  }, season_data: { year: 2026, winners: [
    { name: 'Место действия', slug: 'oleg', city: '' }, { name: 'Самая грустная рок-группа', slug: 'rock' },
  ], stages: [{ name: 'Финал', games: [{ name: 'Финал', date: '2026-12-04', contests: [], teams: [
    { team_slug: 'oleg', team_name: 'Место действия', city: 'Другой город', total: 19, place: 1, is_winner: true },
    { team_slug: 'rock', team_name: 'Самая грустная рок-группа', total: 19, place: 1, is_winner: true },
  ] }] }] } };
  const html = renderToStaticMarkup(<SeasonDetailPage seasonData={season} />);
  const winners = html.slice(html.indexOf('id="p4-season-winners"'), html.indexOf('id="final"'));
  expect(winners).toContain('Чемпионы сезона');
  expect(winners).toContain('Место действия');
  expect(winners).toContain('Самая грустная рок-группа');
  expect(winners.match(/19,0 балла в финале/g)).toHaveLength(2);
  expect(winners).not.toContain('Текущее имя');
  expect(winners).not.toContain('Другой город');
  expect(html).toContain('4 декабря');
  expect(html).not.toContain('Приветствие');
});
