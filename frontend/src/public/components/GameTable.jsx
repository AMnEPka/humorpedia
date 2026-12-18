import { useState, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { Calendar, Users, Award, Video } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import publicApi from '../utils/api';
import { formatDecimalTrim } from '@/utils/number';
import { cleanTeamName } from '@/utils/team';
import { teamStorage } from '../utils/teamStorage';
import { seasonTeamPath } from '../utils/seasonParticipant';
import { normalizeKvnGameName } from '@/utils/kvnGames';
import { containsHTML, sanitizeHTML } from '../utils/sanitize';

function resultPlace(value) {
  const place = Number(value);
  return Number.isInteger(place) && place > 0 ? place : null;
}

function normalizeJuryName(name) {
  return name.trim().replace(/^(?:Члены\s+)?жюри\s*:\s*/i, '')
    .replace(/[*.]+$/, '').trim().replace(/\s+/g, ' ').toLowerCase().replace(/ё/g, 'е');
}

function isDuplicateJury(line, jury) {
  const match = line.trim().match(/^(?:Члены\s+)?жюри\s*:\s*(.*)$/i);
  if (!match) return false;
  const names = match[1].replace(/\.$/, '').split(/,\s*|\s+и\s+/).filter(Boolean);
  if (!names.length || !names.every(name => /^\p{Lu}[\p{L}'’.-]*(?:\s+\p{Lu}[\p{L}'’.-]*)*(?:\s+\([\p{L}\s'’.-]+\))?\**$/u.test(name.trim()))) return false;
  const structured = jury.map(normalizeJuryName);
  if (names.length !== structured.length) return false;
  const matches = names.map(name => {
    const normalized = normalizeJuryName(name);
    return structured.flatMap((other, index) => {
      const sameSurname = normalized.split(' ').at(-1) === other.split(' ').at(-1);
      const surnameOnly = !normalized.includes(' ') || !other.includes(' ');
      return normalized === other || (sameSurname && surnameOnly) ? [index] : [];
    });
  });
  return matches.every(indices => indices.length === 1) && new Set(matches.flat()).size === structured.length;
}

export function GameTable({ game, stageName = '', compact = false, seasonHost, teamData }) {
  const { name, date, date_raw, teams = [], contests = [], jury = [], host = '', notes = '', is_cancelled = false, video_links = [] } = game;
  const [teamNames, setTeamNames] = useState({}); // Кэш названий команд по slug
  const gameNotes = typeof notes === 'string' ? notes.split(/\r?\n/)
    .filter(line => !jury.length || !isDuplicateJury(line, jury)).join('\n').trim() : '';
  const orderedTeams = [...teams].sort((a, b) => {
    const left = resultPlace(a.place) ?? Infinity;
    const right = resultPlace(b.place) ?? Infinity;
    return left === right ? 0 : left - right;
  });
  
  // Определяем, является ли это финалом
  const isFinal = stageName.toLowerCase().includes('финал') && !stageName.toLowerCase().includes('1/8') && 
                  !stageName.toLowerCase().includes('1/4') && !stageName.toLowerCase().includes('1/2') &&
                  !stageName.toLowerCase().includes('четверть') && !stageName.toLowerCase().includes('полу');
  const showStatus = !compact || !isFinal;
  const ResultTable = compact ? 'table' : Table;
  const displayScore = value => {
    if (value === null || value === undefined || String(value).trim() === '') return '-';
    const result = formatDecimalTrim(value, 2);
    return result ? (compact ? result.replace('.', ',') : result) : '-';
  };

  // Загружаем названия команд из локального хранилища
  useEffect(() => {
    if (!teams || teams.length === 0) return;
    
    // Используем функциональную форму setTeamNames, чтобы избежать зависимости от teamNames
    setTeamNames(prevNames => {
      const slugsToLoad = teams
        .map(team => team.team_slug)
        .filter(slug => slug && !prevNames[slug]);
      
      if (slugsToLoad.length === 0) return prevNames;
      
      // Получаем из локального хранилища
      const stored = teamStorage.getTeams(slugsToLoad);
      
      // Формируем map названий (строки для совместимости с существующим кодом)
      const namesMap = { ...prevNames };
      slugsToLoad.forEach(slug => {
        const teamData = stored[slug];
        if (teamData) {
          // Извлекаем name из объекта
          namesMap[slug] = teamData.name || '';
        } else {
          // Если нет в хранилище, используем название из данных игры
          const team = teams.find(t => t.team_slug === slug);
          if (team) {
            namesMap[slug] = team.team_name || '';
          }
        }
      });
      
      return namesMap;
    });
  }, [teams]);

  if (is_cancelled) {
    return (
      <div className="p-4 bg-gray-100 border border-gray-300 rounded-lg">
        <h3 className="font-semibold text-gray-700 mb-2">{normalizeKvnGameName(name)}</h3>
        <p className="text-sm text-gray-600 italic">Игра отменена</p>
      </div>
    );
  }

  return (
    <div className={compact ? 'hp-season-game-detail' : 'border rounded-lg p-4'}>
      {/* Game header */}
      <div className={compact ? 'hp-season-game-meta' : 'mb-4'}>
        {!compact && <h3 className="text-xl font-bold text-gray-900 mb-2">{normalizeKvnGameName(name)}</h3>}
        <div className="flex flex-wrap gap-4 text-sm text-gray-600">
          {!compact && date && (
            <div className="flex items-center gap-1">
              <Calendar className="h-4 w-4" />
              <span>{date}</span>
            </div>
          )}
          {host && (!compact || host !== seasonHost) && (
            <div className="flex items-center gap-1">
              <Users className="h-4 w-4" />
              <span>Ведущий: {host}</span>
            </div>
          )}
          {jury.length > 0 && (
            <div className="flex items-center gap-1">
              {!compact && <Award className="h-4 w-4" />}
              <span>{compact ? 'Жюри — ' : 'Жюри: '}{jury
                .map(name => {
                  // Обрезаем каждый элемент массива, убирая всё после "Конкурсы:" или "Результат игры:"
                  let cleanName = name;
                  const contestsIndex = cleanName.toLowerCase().indexOf('конкурсы:');
                  if (contestsIndex !== -1) {
                    cleanName = cleanName.substring(0, contestsIndex).trim();
                  }
                  const resultIndex = cleanName.toLowerCase().indexOf('результат игры:');
                  if (resultIndex !== -1) {
                    cleanName = cleanName.substring(0, resultIndex).trim();
                  }
                  // Убираем "Жюри:" из начала, если есть
                  cleanName = cleanName.replace(/^[Жж]юри\s*:\s*/i, '').trim();
                  return cleanName;
                })
                .filter(name => {
                  // Убираем пустые строки и элементы, которые начинаются с "Конкурсы:" или "Результат игры:"
                  if (!name || name.length === 0) return false;
                  const trimmed = name.trim();
                  const lower = trimmed.toLowerCase();
                  if (lower.startsWith('конкурсы') || lower.startsWith('результат')) return false;
                  // Убираем названия конкурсов в кавычках (начинаются и заканчиваются кавычками)
                  if ((trimmed.startsWith('«') && trimmed.endsWith('»')) ||
                      (trimmed.startsWith('"') && trimmed.endsWith('"')) ||
                      (trimmed.startsWith("'") && trimmed.endsWith("'"))) {
                    return false;
                  }
                  // Убираем служебные слова
                  if (lower === 'и' || lower === 'а' || lower === 'но' || lower === 'или') {
                    return false;
                  }
                  return true;
                })
                .join(', ')}</span>
            </div>
          )}
        </div>
      </div>

      {/* Results table */}
      {compact && teams.length > 0 && <p className="hp-season-scroll-hint">Таблицу можно прокрутить по горизонтали</p>}
      {teams.length > 0 ? (
        <div className={compact ? 'hp-season-table-scroll' : 'overflow-x-auto'}
          role={compact ? 'region' : undefined} tabIndex={compact ? 0 : undefined}
          aria-label={compact ? `Оценки — ${name || stageName}` : undefined}>
          <ResultTable>
            <TableHeader>
              <TableRow>
                <TableHead className="w-[60px]">{compact ? 'Место' : 'М'}</TableHead>
                <TableHead>Команда</TableHead>
                {contests.map((contest, idx) => (
                  <TableHead key={idx} className="text-center">{contest}</TableHead>
                ))}
                <TableHead className="text-center">Итого</TableHead>
                {showStatus && <TableHead className="w-[100px]">Результат</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {orderedTeams.map((team, idx) => {
                const path = seasonTeamPath(team.team_slug, teamData);
                const label = cleanTeamName(team.team_name) || cleanTeamName(teamNames[team.team_slug]) || team.team_slug;
                const isPassed = team.passed || team.is_winner;
                const isWinner = team.is_winner;
                const isAdditional = team.is_additional;  // Добор
                
                // Определяем цвет и классы
                const bgColor = isAdditional ? 'bg-yellow-50' : (isPassed ? 'bg-green-50' : '');
                const textColor = isAdditional ? 'text-yellow-700' : (isPassed ? 'text-green-700' : '');
                
                return (
                  <TableRow 
                    key={idx} 
                    className={compact ? undefined : bgColor}
                    data-winner={compact && isWinner ? true : undefined}
                  >
                    <TableCell className="font-medium">{resultPlace(team.place) ?? '—'}</TableCell>
                    <TableCell>
                      <div className="flex items-center gap-2">
                        {path ? (
                          <Link 
                            to={path}
                            className={`font-medium hover:underline ${textColor}`}
                          >
                            {label}
                          </Link>
                        ) : (
                          <span className={`font-medium ${textColor}`}>
                            {label}
                          </span>
                        )}
                        {isWinner && !compact && (
                          <Badge variant="default" className="bg-yellow-600">
                            🏆
                          </Badge>
                        )}
                      </div>
                      {compact && team.city && <small className="hp-season-team-city">{team.city}</small>}
                    </TableCell>
                    {contests.map((contest, contestIdx) => (
                      <TableCell key={contestIdx} className="text-center">
                        {team.scores && team.scores[contest] !== undefined 
                          ? displayScore(team.scores[contest])
                          : '-'
                        }
                      </TableCell>
                    ))}
                    <TableCell className="text-center font-semibold">
                      {team.total !== null && team.total !== undefined
                        ? displayScore(team.total)
                        : '-'
                      }
                    </TableCell>
                    {showStatus && <TableCell>
                      {isPassed && (
                        <Badge 
                          variant="outline" 
                          className={isAdditional 
                            ? 'bg-yellow-100 text-yellow-800 border-yellow-300' 
                            : (isFinal ? 'bg-yellow-600 text-white border-yellow-700' : 'bg-green-100 text-green-800 border-green-300')
                          }
                        >
                          {isFinal ? (isWinner ? 'Чемпион' : 'Финалист') : (isWinner ? 'Победитель' : (isAdditional ? 'Добор' : 'Прошёл'))}
                        </Badge>
                      )}
                    </TableCell>}
                  </TableRow>
                );
              })}
            </TableBody>
          </ResultTable>
        </div>
      ) : (
        <p className="text-gray-500 italic">Результаты игры отсутствуют</p>
      )}

      {gameNotes && (
        <div className="mt-3 text-sm text-gray-600" role="note" aria-label="Примечание к игре">
          {containsHTML(gameNotes)
            ? <div className="prose prose-sm max-w-none" dangerouslySetInnerHTML={{ __html: sanitizeHTML(gameNotes) }} />
            : <p className="whitespace-pre-line">{gameNotes}</p>}
        </div>
      )}

      {/* Video links */}
      {video_links.length > 0 && (
        <div className="mt-4 pt-4 border-t">
          <div className="flex items-center gap-2 mb-2">
            <Video className="h-4 w-4 text-gray-600" />
            <span className="text-sm font-semibold text-gray-700">Видео:</span>
          </div>
          <div className="flex flex-wrap gap-2">
            {video_links.map((link, idx) => (
              <a
                key={idx}
                href={link}
                target="_blank"
                rel="noopener noreferrer"
                className="text-sm text-blue-600 hover:text-blue-800 hover:underline"
              >
                {link}
              </a>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
