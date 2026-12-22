import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useEffect, useRef, useState } from 'react';
import { AppLink } from './AppLink';
import { HabitPanel } from './HabitPanel';
import { ApiClient, ensurePlayerAuthorization, getActivePlayerId } from '../api/client';
import type { PatternsReport, PlayerGamesPage, PlayerOnboardingRead, PuzzleStartRead, WeeklyReport } from '../api/types';
import { OnboardingCard } from './OnboardingCard';
import { latestGameLabel, resultText } from './gameLabel';
import { PieceMark } from './PieceMark';
import { CardRow, Column } from './Layout';
import { Button, Panel } from './Primitives';
import { mistakeName, ProvisionalNote } from './provisional';
import { FeltPlate, Rules, type Figure } from './Study';
import { seenIn, tooFewGames } from './recentMistakes';

interface TodayData {
  games: PlayerGamesPage;
  weekly: WeeklyReport;
  patterns: PatternsReport;
  puzzles: PuzzleStartRead;
  onboarding: PlayerOnboardingRead | null;
  onboardingError: ReactNode | null;
}

export function TodayScreen({ onNavigate }: { onNavigate: (path: string) => void }) {
  const [data, setData] = useState<TodayData | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const [request, setRequest] = useState(0);
  const [onboardingNotice, setOnboardingNotice] = useState('');
  const nextStepButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    let cancelled = false;
    void ensurePlayerAuthorization(getActivePlayerId())
      .then(async (playerId) => {
        const [games, weekly, patterns, puzzles, onboarding] = await Promise.all([
          ApiClient.getPlayerGames(playerId),
          ApiClient.getWeeklyReport(playerId),
          ApiClient.getPlayerPatterns(playerId),
          ApiClient.getActivePuzzleRun(),
          ApiClient.getPlayerOnboarding(playerId)
            .then(record => ({ record, error: null }))
            .catch((cause: unknown) => ({ record: null, error: errorNotice(cause, 'load your introduction') })),
        ]);
        if (!cancelled) setData({ games, weekly, patterns, puzzles, onboarding: onboarding.record, onboardingError: onboarding.error });
      })
      .catch((cause: unknown) => {
        if (!cancelled) setError(errorNotice(cause, 'load your reports'));
      });
    return () => { cancelled = true; };
  }, [request]);

  const daily = data?.puzzles.daily;
  const activePuzzle = data?.puzzles.run?.state === 'active';
  const hasPuzzlePractice = Boolean(activePuzzle || daily && (daily.total > 0 || daily.rated_count > 0 || daily.overdue_count > 0));
  const latestGame = data?.games.items[0];
  const latestAnalysedGame = data?.games.items.find(game => game.diagnosis_count > 0);
  const recentGames = latestGame ? [latestGame, ...(latestAnalysedGame && latestAnalysedGame !== latestGame ? [latestAnalysedGame] : [])] : [];
  const tooFew = data && data.patterns.eligible_game_count > 0 ? tooFewGames(data.patterns) : null;
  const frequentMistakes = data && !tooFewGames(data.patterns) ? data.patterns.recent_mistakes.slice(0, 3) : [];
  const hasSkills = Boolean(tooFew || frequentMistakes.length);
  const figures: Figure[] = [];
  if (daily && hasPuzzlePractice) {
    figures.push(
      { label: 'Spot64 puzzle rating', value: Math.round(daily.rating), note: `${daily.provisional ? 'Provisional, ' : ''}${daily.rated_count} rated ${daily.rated_count === 1 ? 'puzzle' : 'puzzles'}` },
      { label: 'Daily puzzles done', value: `${daily.completed} / ${daily.total}`, note: `${daily.overdue_count} overdue ${daily.overdue_count === 1 ? 'review' : 'reviews'}` },
    );
  }
  if (data?.weekly.games_played) figures.push({ label: 'Games this week', value: data.weekly.games_played, note: 'Last 7 days' });
  if (data?.weekly.active_concepts_observed) figures.push({ label: 'Skills observed', value: data.weekly.active_concepts_observed, note: 'Last 7 days' });

  const puzzleLabel = activePuzzle ? 'Continue puzzles' : 'Start puzzles';
  const nextStep = activePuzzle ? { label: puzzleLabel, path: '/puzzles', piece: 'knight' as const, description: 'Resume your active puzzle' }
    : data?.onboarding?.status === 'pending' && !latestGame ? { label: 'Play', path: '/play', piece: 'king' as const, description: 'Play your first game against Spot64' }
    : latestGame && latestGame.diagnosis_count === 0 ? { label: 'Review', path: `/games/${encodeURIComponent(latestGame.id)}/analysis`, piece: 'bishop' as const, description: 'Review your latest game' }
    : latestGame && latestGame.diagnosis_count > 0 ? { label: 'Train', path: '/training', piece: 'knight' as const, description: 'Practise a lesson from your games' }
    : data?.puzzles.status === 'idle' ? { label: puzzleLabel, path: '/puzzles', piece: 'knight' as const, description: 'Choose a puzzle to practise' }
    : { label: 'Play', path: '/play', piece: 'king' as const, description: 'Put your ideas on the board' };

  function updateOnboarding(onboarding: PlayerOnboardingRead) {
    setData(current => current ? { ...current, onboarding } : current);
    if (onboarding.status === 'skipped') {
      setOnboardingNotice('Introduction skipped. Your identity and progress are kept.');
      nextStepButton.current?.focus();
    }
  }

  // A card without its neighbour takes the whole row.
  const pairedProgress = Boolean(latestGame && figures.length);
  const pairedPractice = hasPuzzlePractice && hasSkills;
  return (
    <Column className="today-screen" aria-labelledby="today-title">
      <header className="today-heading">
        <p className="eyebrow">Your study table</p>
        <h1 id="today-title">Today</h1>
        <p>A game to play. A moment to understand. A skill to practise.</p>
      </header>
      {error ? (
        <>
          <div className="study-cards" role="group" aria-label="Choose your next step">
            <Button className="study-card" variant="primary" onClick={() => onNavigate('/play')}><PieceMark piece="king" /><strong>Play</strong><span>Put your ideas on the board</span></Button>
            <Button className="study-card" onClick={() => onNavigate('/training')}><PieceMark piece="knight" /><strong>Train</strong><span>Practise with a daily lesson</span></Button>
            <Button className="study-card" onClick={() => onNavigate('/games')}><PieceMark piece="bishop" /><strong>Review</strong><span>Learn from your own games</span></Button>
          </div>
          <div role="alert" className="report-error">
            <p>Today’s reports could not load: {error}</p>
            <button onClick={() => { setError(null); setRequest(value => value + 1); }}>Try again</button>
          </div>
        </>
      ) : !data ? <p className="ui-loading" role="status">Loading your study table…</p> : (
        <CardRow className="today-panels" data-paired-progress={pairedProgress}>
          {data.onboarding && (data.onboarding.status === 'pending' || data.onboarding.status === 'in_progress')
            ? <OnboardingCard initialRecord={data.onboarding} onNavigate={onNavigate} onChange={updateOnboarding} /> : null}
          <Panel title="Your next step" className="today-next" data-span="row">
            {onboardingNotice ? <p role="status">{onboardingNotice}</p> : null}
            <Button ref={nextStepButton} className="study-card" variant="primary" onClick={() => onNavigate(nextStep.path)}>
              <PieceMark piece={nextStep.piece} /><strong>{nextStep.label}</strong><span>{nextStep.description}</span>
            </Button>
            {data.onboardingError ? <div role="alert">
              <p>Introduction could not load: {data.onboardingError}</p>
              <button onClick={() => setRequest(value => value + 1)}>Retry introduction</button>
            </div> : null}
          </Panel>
          {latestGame ? (
            <Panel className="today-recent" title="Your latest game" data-span={pairedProgress ? undefined : 'row'}>
              {recentGames.map(game => <div key={game.id} className="today-game">
                <p>{latestGameLabel(game, getActivePlayerId())}</p>
                <p className="muted">{resultText(game.result)}{game.diagnosis_count > 0 ? ` · ${game.diagnosis_count} ${game.diagnosis_count === 1 ? 'lesson' : 'lessons'}` : ''}</p>
                <AppLink className="study-link" path={`/games/${encodeURIComponent(game.id)}/analysis`} onNavigate={onNavigate}>
                  {recentGames.length > 1 && game === latestGame ? 'Review latest game' : 'Review this game'}</AppLink>
              </div>)}
            </Panel>
          ) : null}
          {figures.length > 0 ? <FeltPlate label="Today in figures" figures={figures} /> : null}
          {hasPuzzlePractice && daily ? (
            <Panel className="today-practice" title="Your puzzle practice" data-span={pairedPractice ? undefined : 'row'}>
              <p>{daily.completed} of {daily.total} completed · {daily.remaining} remaining · {daily.overdue_count} overdue reviews</p>
              <AppLink className="study-link" path="/puzzles" onNavigate={onNavigate}>{puzzleLabel}</AppLink>
              <Rules><p>{daily.message}</p><p>A separate practice rating, not chess strength or theme mastery. Daily sets reset at UTC midnight.</p></Rules>
            </Panel>
          ) : null}
          {data && hasSkills ? (
            <Panel className="today-skill-panel" title="Skills to practise" data-span={pairedPractice ? undefined : 'row'}>
              {tooFew ? <p>{tooFew}</p> : <ul className="today-skills">{frequentMistakes.map(mistake => <li key={mistake.concept}>
                {mistakeName(mistake.name, data.patterns.provisional.includes(mistake.concept))} <span className="meta">{seenIn(mistake, data.patterns, 'your')}</span></li>)}</ul>}
              {frequentMistakes.some(mistake => data.patterns.provisional.includes(mistake.concept)) ? <ProvisionalNote /> : null}
            </Panel>
          ) : null}
          <HabitPanel playerId={getActivePlayerId()} patterns={data.patterns} onNavigate={onNavigate} today />
        </CardRow>
      )}
    </Column>
  );
}
