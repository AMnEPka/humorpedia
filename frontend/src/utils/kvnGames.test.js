import { gameProtocolAnchor, gameProtocolHref, normalizeKvnGameName, normalizeKvnStageName, sortTeamSeasonsNewest } from './kvnGames';

it.each([
  ['1/4 финала', '1/4 финала'], ['Четвертьфиналы', '1/4 финала'],
  ['1/2', '1/2 финала'], ['Полуфиналы', '1/2 финала'], ['Финал', 'Финал'],
  ['1/8', '1/8 финала'], ['1/8 финала', '1/8 финала'],
  ['1/8 + 1/4 финала', '1/8 + 1/4 финала'], ['Утешительный полуфинал', 'Утешительный полуфинал'],
  ['Финалы', 'Финалы'],
])('стадия %s получает подпись %s', (name, expected) => {
  expect(normalizeKvnStageName(name)).toBe(expected);
});

it.each([
  ['Первая 1/4 финала', 'Первая 1/4 финала'], ['Вторая 1/4', 'Вторая 1/4 финала'],
  ['Первая игра 1/4 финала', 'Первая 1/4 финала'], ['Первый четвертьфинал', 'Первая 1/4 финала'],
  ['Третья 1/2 финала', 'Третья 1/2 финала'], ['Второй полуфинал', 'Вторая 1/2 финала'],
  ['Четвертая 1/8 финала', 'Четвёртая 1/8 финала'], ['Пятая 1/8', 'Пятая 1/8 финала'],
  ['Вторая игра 1/8 финала', 'Вторая 1/8 финала'], ['1/4 финала', '1/4 финала'],
  ['Первый финал', 'Первый финал'],
  ['Первая 1/8 + 1/4 финала', 'Первая 1/8 + 1/4 финала'],
  ['Первая игра двухсерийного полуфинала', 'Первая игра двухсерийного полуфинала'],
  ['Кубок мэра Москвы', 'Кубок мэра Москвы'], ['Блок 2', 'Блок 2'], ['Финал 1', 'Финал 1'],
])('игра %s получает подпись %s', (name, expected) => {
  expect(normalizeKvnGameName(name)).toBe(expected);
});

it('упорядочивает всю карточку по годам, затем по приоритету лиг, не изменяя данные и игры API', () => {
  const games = Object.freeze([{ game_order: 2, date: '' }, { game_order: 1, date: '2025-01-01' }]);
  const seasons = Object.freeze([
    Object.freeze({ _id: 'old-main', season_year: 2023, tournament: { order: 1 } }),
    Object.freeze({ _id: 'new-secondary', season_year: 2025, tournament: { order: 2 }, games }),
    Object.freeze({ _id: 'unknown', season_year: null, tournament: { order: 0 } }),
    Object.freeze({ _id: 'new-main', season_year: '2025', tournament: { order: 1 } }),
    Object.freeze({ _id: 'nonstandard', season_year: 2024, tournament: null }),
  ]);
  const sorted = sortTeamSeasonsNewest(seasons);
  expect(sorted.map(season => season._id)).toEqual(['new-main', 'new-secondary', 'nonstandard', 'old-main', 'unknown']);
  expect(seasons[0]._id).toBe('old-main');
  expect(sorted[1].games).toBe(games);
});

it('кодирует канонический ID только в URL, а DOM-якорь оставляет исходным', () => {
  expect(gameProtocolAnchor('игра / 1#2%')).toBe('game-игра / 1#2%');
  expect(gameProtocolHref('kvn/vl-kvn/vl-2025', 'игра / 1#2%')).toBe('/kvn/vl-kvn/vl-2025#game-%D0%B8%D0%B3%D1%80%D0%B0%20%2F%201%232%25');
  expect(gameProtocolAnchor(null)).toBeNull();
  expect(gameProtocolHref('/kvn/season', null)).toBeNull();
  expect(gameProtocolHref(null, 'id')).toBeNull();
  expect(gameProtocolHref('/shows/project/season-3', 'id')).toBeNull();
});
