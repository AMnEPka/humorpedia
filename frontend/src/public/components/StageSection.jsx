import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { GameTable } from './GameTable';
import { ChevronDown } from 'lucide-react';
import { useEffect, useRef } from 'react';
import { gameProtocolAnchor, normalizeKvnGameName, normalizeKvnStageName } from '@/utils/kvnGames';

const shortDate = new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'long', timeZone: 'UTC' });
const scoreFormat = new Intl.NumberFormat('ru-RU', { minimumFractionDigits: 1, maximumFractionDigits: 2 });

export function formatSeasonScore(value) {
  return value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value))
    ? scoreFormat.format(value) : '';
}

function SeasonGame({ game, stageName, seasonHost, index, defaultOpen, protocolId, teamData }) {
  const details = useRef(null);
  const anchor = gameProtocolAnchor(protocolId);
  useEffect(() => {
    if (!anchor) return undefined;
    const openRequestedGame = () => {
      try { if (decodeURIComponent(window.location.hash.slice(1)) === anchor) details.current.open = true; }
      catch { /* A malformed fragment does not affect other season games. */ }
    };
    openRequestedGame();
    window.addEventListener('hashchange', openRequestedGame);
    return () => window.removeEventListener('hashchange', openRequestedGame);
  }, [anchor]);
  const title = normalizeKvnGameName(game.name) || `Игра ${index + 1}`;
  const leader = game.teams?.find(team => team.is_winner) || game.teams?.find(team => Number(team.place) === 1);
  const total = formatSeasonScore(leader?.total);
  const timestamp = /^\d{4}-\d{2}-\d{2}(?:$|T)/.test(game.date || '') ? Date.parse(game.date) : NaN;
  const date = Number.isFinite(timestamp) ? shortDate.format(timestamp) : game.date || game.date_raw;
  return <details ref={details} id={anchor || undefined} tabIndex={anchor ? -1 : undefined} className="hp-season-game" open={defaultOpen}>
    <summary>
      <span><strong>{title}</strong>{date && <small>{date}</small>}</span>
      {total && !game.is_cancelled && <span className="hp-season-game-score"><span>{leader.team_name}</span><strong>{total}</strong></span>}
      <ChevronDown size={17} aria-hidden="true" />
    </summary>
    <GameTable game={game} stageName={stageName} seasonHost={seasonHost} teamData={teamData} compact />
  </details>;
}

export function StageSection({ stage, collapsible = false, defaultOpen = false, seasonHost, protocolGameIds = [], teamData }) {
  const { name, comment = '', games = [], additional_teams = [], additional_notes = '', notes = '' } = stage;

  // Проверяем, является ли notes HTML контентом (для Кубка мэра и т.п.)
  const isHtmlNotes = notes && notes.includes('<');
  
  const StageCard = collapsible ? 'div' : Card;
  const StageHeader = collapsible ? 'div' : CardHeader;
  const StageBody = collapsible ? 'div' : CardContent;
  return (
    <div className={collapsible ? 'hp-season-stage' : 'mb-12'}>
      <StageCard>
        {(!collapsible || comment.trim() || (notes && !isHtmlNotes)) && <StageHeader>
          {!collapsible && <CardTitle className="text-2xl">{normalizeKvnStageName(name)}</CardTitle>}
          {comment.trim() && (
            <p className="text-sm text-gray-700 whitespace-pre-line mt-2">{comment}</p>
          )}
          {/* Показываем notes как текст только если это не HTML */}
          {notes && !isHtmlNotes && (
            <p className="text-sm text-gray-600 mt-2">{notes}</p>
          )}
        </StageHeader>}
        <StageBody>
          {games.length === 0 && !notes && (
            <p className="text-gray-500 italic">Информация об играх отсутствует</p>
          )}
          
          {/* Для стадий без игр (Кубок мэра) - показываем HTML контент */}
          {/* Также показываем HTML notes если есть игры, но notes содержит важный текст */}
          {isHtmlNotes && (
            <div className="prose max-w-none mb-6" dangerouslySetInnerHTML={{ __html: notes }} />
          )}
          
          {games.map((game, gameIdx) => collapsible ? (
            <SeasonGame key={gameIdx} game={game} stageName={name} seasonHost={seasonHost} index={gameIdx} defaultOpen={defaultOpen} protocolId={protocolGameIds[gameIdx]} teamData={teamData} />
          ) : (
            <div key={gameIdx} id={gameProtocolAnchor(protocolGameIds[gameIdx]) || undefined} tabIndex={protocolGameIds[gameIdx] ? -1 : undefined} className="mb-8 last:mb-0 scroll-mt-24">
              <GameTable game={game} stageName={name} teamData={teamData} />
            </div>
          ))}

          {/* Additional teams (добор) */}
          {additional_teams.length > 0 && (
            <div className="mt-6 p-4 bg-yellow-50 border border-yellow-200 rounded-lg">
              <h4 className="font-semibold text-yellow-900 mb-2">Добор</h4>
              <div className="flex flex-wrap gap-2 mb-2">
                {additional_teams.map((team, idx) => (
                  <Badge key={idx} variant="outline" className="bg-yellow-100 text-yellow-800 border-yellow-300">
                    {team}
                  </Badge>
                ))}
              </div>
              {additional_notes && (
                <p className="text-sm text-yellow-800">{additional_notes}</p>
              )}
            </div>
          )}
        </StageBody>
      </StageCard>
    </div>
  );
}

