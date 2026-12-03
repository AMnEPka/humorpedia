import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import TeamParticipations from './TeamParticipations';
import publicApi from '../../utils/api';

jest.mock('../../utils/api', () => ({ getTeamParticipations: jest.fn() }));

it('показывает годы глобально и сохраняет порядок игр API с точными ссылками на протоколы', async () => {
  const host = document.createElement('div');
  document.body.appendChild(host);
  const root = createRoot(host);
  publicApi.getTeamParticipations.mockResolvedValue({ data: { seasons: [
    { _id: 'old', season_year: 2023, season_title: 'Высшая лига 2023', season_path: 'kvn/vl-kvn/vl-2023', tournament_id: 'main', tournament: { title: 'Высшая лига', order: 1, page_path: 'kvn/vl-kvn' } },
    { _id: 'new-secondary', season_year: 2025, season_title: 'Первая лига 2025', season_path: 'kvn/1l-kvn/1l-2025', tournament_id: 'secondary', tournament: { title: 'Первая лига', order: 2 }, games: [
      { _id: 'no-date', game_id: 'one / #', stage_name: '1/4 финала', game_name: 'Третья 1/4 финала', date: '' },
      { _id: 'with-date', game_id: 'two', stage_name: '1/8 финала', game_name: 'Четвертая 1/8 финала', date: '2025-01-01' },
    ] },
    { _id: 'new-main', season_year: 2025, season_title: 'Высшая лига 2025', season_path: 'kvn/vl-kvn/vl-2025', tournament_id: 'main', tournament: { title: 'Высшая лига', order: 1 } },
  ] } });
  try {
    await act(async () => root.render(<MemoryRouter><TeamParticipations teamSlug="test" /></MemoryRouter>));
    const titles = [...host.querySelectorAll('a')].map(link => link.textContent);
    expect(titles.indexOf('Высшая лига 2025')).toBeLessThan(titles.indexOf('Первая лига 2025'));
    expect(titles.indexOf('Первая лига 2025')).toBeLessThan(titles.indexOf('Высшая лига 2023'));
    expect(host.querySelector('a[href="/kvn/vl-kvn"]')).not.toBeNull();
    await act(async () => host.querySelector('button[aria-expanded]').click());
    const rows = [...host.querySelectorAll('tbody tr')];
    expect(rows[0].textContent).toContain('Третий четвертьфинал');
    expect(rows[1].textContent).toContain('Четвёртая игра 1/8 финала');
    expect(rows[0].querySelector('a').getAttribute('href')).toBe('/kvn/1l-kvn/1l-2025#game-one%20%2F%20%23');
    expect(host.querySelector('a[href="/kvn/1l-kvn/1l-2025"]')).not.toBeNull();
  } finally {
    await act(async () => root.unmount());
    host.remove();
  }
});

it('не создаёт KVN-якоря и не переименовывает игры сезона другого шоу', async () => {
  const host = document.createElement('div');
  document.body.appendChild(host);
  const root = createRoot(host);
  publicApi.getTeamParticipations.mockResolvedValue({ data: { seasons: [{
    _id: 'show-season', season_year: 2025, season_title: 'Сезон другого шоу',
    season_path: 'shows/project/season-3', tournament: { title: 'Другое шоу' },
    games: [{ _id: 'show-game', game_id: 'show-protocol', stage_name: '1/4 финала', game_name: 'Третья 1/4 финала' }],
  }] } });
  try {
    await act(async () => root.render(<MemoryRouter><TeamParticipations teamSlug="show-team" /></MemoryRouter>));
    await act(async () => host.querySelector('button[aria-expanded]').click());
    const row = host.querySelector('tbody tr');
    expect(row.textContent).toContain('1/4 финала');
    expect(row.textContent).toContain('Третья 1/4 финала');
    expect(row.querySelector('a')).toBeNull();
    expect(host.querySelector('a[href="/shows/project/season-3"]')).not.toBeNull();
  } finally {
    await act(async () => root.unmount());
    host.remove();
  }
});
