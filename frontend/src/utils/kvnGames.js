const ORDINALS = [
  ['Первый', 'Первая'], ['Второй', 'Вторая'], ['Третий', 'Третья'],
  ['Четвёртый', 'Четвёртая'], ['Пятый', 'Пятая'], ['Шестой', 'Шестая'],
  ['Седьмой', 'Седьмая'], ['Восьмой', 'Восьмая'], ['Девятый', 'Девятая'], ['Десятый', 'Десятая'],
];
const normalized = value => String(value || '').trim().replace(/\s+/g, ' ');
const lower = value => normalized(value).toLowerCase().replace(/ё/g, 'е');

function regularStage(name) {
  const value = lower(name);
  if (/^(?:1\s*\/\s*4(?: финала)?|четвертьфинал(?:ы|а)?)$/.test(value)) return 'quarter';
  if (/^(?:1\s*\/\s*2(?: финала)?|полуфинал(?:ы|а)?)$/.test(value)) return 'semi';
  if (/^1\s*\/\s*8(?: финала)?$/.test(value)) return 'eighth';
  if (/^финал$/.test(value)) return 'final';
  return null;
}

const STAGES = { quarter: 'Четвертьфинал', semi: 'Полуфинал', eighth: '1/8 финала', final: 'Финал' };

export function normalizeKvnStageName(name) {
  return STAGES[regularStage(name)] || normalized(name);
}

export function normalizeKvnGameName(name) {
  const value = normalized(name);
  const simple = regularStage(value);
  if (simple) return STAGES[simple];
  const match = /^(\S+)(?: игра)? (.+)$/i.exec(value);
  if (!match) return value;
  const ordinal = ORDINALS.find(forms => forms.some(form => lower(form) === lower(match[1])));
  const stage = regularStage(match[2]);
  if (!ordinal || !stage) return value;
  if (stage === 'eighth') return `${ordinal[1]} игра 1/8 финала`;
  return `${ordinal[0]} ${STAGES[stage].toLowerCase()}`;
}

export function sortTeamSeasonsNewest(seasons = []) {
  const year = season => {
    const value = Number(season.season_year);
    return Number.isFinite(value) && value > 0 ? value : -Infinity;
  };
  return [...seasons].sort((left, right) => {
    const leftYear = year(left);
    const rightYear = year(right);
    if (leftYear !== rightYear) return leftYear > rightYear ? -1 : 1;
    return (left.tournament?.order ?? 999) - (right.tournament?.order ?? 999);
  });
}

export function gameProtocolAnchor(gameId) {
  return gameId !== null && gameId !== undefined && String(gameId).trim() ? `game-${gameId}` : null;
}

export function isKvnSeasonPath(path) {
  return typeof path === 'string' && /^\/?kvn\//.test(path);
}

export function gameProtocolHref(seasonPath, gameId) {
  if (!isKvnSeasonPath(seasonPath) || !gameProtocolAnchor(gameId)) return null;
  const path = seasonPath.startsWith('/') ? seasonPath : `/${seasonPath}`;
  return `${path.split('#')[0]}#game-${encodeURIComponent(gameId)}`;
}
