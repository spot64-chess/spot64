import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { AppLink } from './AppLink';
import { PuzzleLibraryControls, usePuzzleImport } from './PuzzleImport';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Chess, type Square } from 'chess.js';
import { ApiClient, PuzzleConflictError } from '../api/client';
import type { PuzzleMode, PuzzleModesRead, PuzzleMistakesRead, PuzzleMistakeStartRead, PuzzleRunCreate, PuzzleRunRead, PuzzleStartRead } from '../api/types';
import { browserUpdateStatus } from '../platform';
import { PuzzleRound, type RoundBaseline } from './PuzzleRound';
import { CriticalMomentReview } from './CriticalMomentReview';
import { openBoardAnchor } from './useBoardFit';
import './PuzzlesScreen.css';
import { skillLabel } from '../labels';
import { mistakeName, ProvisionalNote } from './provisional';
import { Column } from './Layout';
import { Button, LoadingLine, Panel } from './Primitives';
import { Rules } from './Study';
import { themeGroups } from './puzzleThemes';
import './WorkingScreens.css';

const PIECES = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' } as const;

/** The opponent's move that the board marks, for players who can't see the mark. */
function lastMoveText(fen: string, uci: string): string {
  const to = uci.slice(2, 4) as Square;
  const { color, type } = new Chess(fen).get(to)!;
  const side = color === 'w' ? 'White' : 'Black';
  return uci[4] ? `${side} promoted a pawn to a ${PIECES[type]} on ${to}.` : `${side} moved the ${PIECES[type]} from ${uci.slice(0, 2)} to ${to}.`;
}

function sanLine(fen: string, line: string[]): string {
  const game = new Chess(fen);
  return line.map(move => game.move(move).san).join(' ');
}

const STREAK_RESETS: Record<string, string> = {
  hint: 'Your last streak ended when you used a hint.',
  failed: 'Your last streak ended on a wrong move.',
  abandoned: 'Your last streak ended when you gave up a puzzle.',
};

export function PuzzlesScreen({ onNavigate }: { onNavigate: (path: string) => void }) {
  const puzzleImport = usePuzzleImport();
  const [practiceRequest] = useState(() => new URLSearchParams(window.location.search));
  const practiceStarted = useRef(false);
  const [patternUnavailable, setPatternUnavailable] = useState(false);
  const [run, setRun] = useState<PuzzleRunRead | null>(null);
  const [catalog, setCatalog] = useState<PuzzleStartRead | null>(null);
  const [pending, setPending] = useState(true);
  const [error, setError] = useState<{ content: ReactNode; retry: () => Promise<void> } | null>(null);
  const [notice, setNotice] = useState<string | PuzzleConflictError>('');
  const [needsRefresh, setNeedsRefresh] = useState(false);
  const [mode, setMode] = useState<PuzzleMode | 'mistakes'>('daily');
  const [theme, setTheme] = useState('');
  const [modes, setModes] = useState<PuzzleModesRead | null>(null);
  const [modesError, setModesError] = useState<ReactNode>(null);
  const [mistakes, setMistakes] = useState<PuzzleMistakesRead | null>(null);
  const [mistake, setMistake] = useState<(PuzzleMistakeStartRead & { game_id: string }) | null>(null);
  const [openedMistakes, setOpenedMistakes] = useState<(PuzzleMistakeStartRead & { game_id: string })[]>([]);
  const retryPanel = useRef<HTMLDivElement>(null);
  const retryButton = useRef<HTMLButtonElement | null>(null);
  const mistakeHeading = useRef<HTMLHeadingElement>(null);
  const [baseline, setBaseline] = useState<(RoundBaseline & { runId: string }) | null>(null);
  const busy = useRef(false);
  const generation = useRef(0);

  const start = useCallback(async (body?: PuzzleRunCreate, related = false): Promise<void> => {
    if (busy.current) return;
    busy.current = true;
    const request = ++generation.current;
    setPending(true); setError(null);
    if (body) {
      setPatternUnavailable(false);
    }
    try {
      const result = body ? await ApiClient.startPuzzleRun(body) : await ApiClient.getActivePuzzleRun();
      if (request !== generation.current) return;
      setCatalog(result); setRun(result.run); setNeedsRefresh(false);
      if (!result.run && related) setPatternUnavailable(true);
      if (result.run) {
        setMode(result.run.mode);
        if (result.run.theme) setTheme(result.run.theme);
        if (result.run.state === 'active') setBaseline({ runId: result.run.run_id, rating: result.run.daily.rating, streak: result.run.streak.current });
      }
      setNotice('');
    } catch (failure) {
      if (request === generation.current) {
        setNotice('');
        setError({ content: errorNotice(failure, 'load the puzzle'), retry: () => start(body, related) });
        if (related) setPatternUnavailable(true);
      }
    } finally {
      if (request === generation.current) { busy.current = false; setPending(false); }
    }
  }, []);

  useEffect(() => {
    void start();
    void ApiClient.getPuzzleModes().then(result => {
      setModes(result);
      setTheme(current => current || result.themes[0] || '');
    }).catch(failure => setModesError(errorNotice(failure, 'load practice modes')));
    return () => { generation.current += 1; busy.current = false; };
  }, [start]);

  const mutate = async (action: 'move' | 'hint' | 'abandon', move?: string) => {
    if (!run || run.state !== 'active' || busy.current || needsRefresh) return;
    busy.current = true;
    const request = generation.current;
    setPending(true); setError(null);
    const expected = { expected_cursor: run.cursor, expected_revision: run.revision };
    try {
      const next = action === 'move'
        ? await ApiClient.submitPuzzleMove(run.run_id, { ...expected, move: move! })
        : action === 'hint'
          ? await ApiClient.revealPuzzleHint(run.run_id, { ...expected, step: Math.min(3, run.hint_step + 1) as 1 | 2 | 3 })
          : await ApiClient.abandonPuzzleRun(run.run_id, expected);
      if (request !== generation.current) return;
      setRun(next);
      const committed = next.played_moves.slice(run.played_moves.length);
      const moveAnnouncements = committed.map((uci, index) => {
        const white = (run.fen.split(' ')[1] === 'w') !== (index % 2 === 1);
        const promoted = uci[4] ? `, promoting to ${{ q: 'queen', r: 'rook', b: 'bishop', n: 'knight' }[uci[4] as 'q' | 'r' | 'b' | 'n']}` : '';
        return `${white ? 'White' : 'Black'} played ${uci.slice(0, 2)} to ${uci.slice(2, 4)}${promoted}.`;
      }).join(' ');
      setNotice(action === 'move' && next.wrong_attempts > run.wrong_attempts
        ? next.state === 'active' ? 'Not the solution. Try again.' : 'Not the solution.'
        : action === 'move' ? `Correct. ${moveAnnouncements}${next.state === 'active' ? ' Keep going.' : ''}` : '');
      return next;
    } catch (failure) {
      if (request !== generation.current) return;
      if (failure instanceof PuzzleConflictError) {
        setRun(failure.run);
        setNotice(failure);
      } else {
        setError({ content: errorNotice(failure, 'update the puzzle'), retry: refresh });
        setNeedsRefresh(true);
      }
    } finally {
      if (request === generation.current) { busy.current = false; setPending(false); }
    }
  };

  const refresh = async (): Promise<void> => {
    if (!run || busy.current) return;
    busy.current = true;
    const request = generation.current;
    setPending(true); setError(null);
    try {
      const next = await ApiClient.getPuzzleRun(run.run_id);
      if (request !== generation.current) return;
      setRun(next); setNeedsRefresh(false);
      setNotice('');
    } catch (failure) {
      if (request === generation.current) setError({ content: errorNotice(failure, 'refresh the puzzle'), retry: refresh });
    } finally {
      if (request === generation.current) { busy.current = false; setPending(false); }
    }
  };

  const loadMistakes = useCallback(async function loadMistakes(offset = 0): Promise<void> {
    if (busy.current) return;
    busy.current = true; setPending(true); setError(null);
    const request = generation.current;
    try {
      const result = await ApiClient.getPuzzleMistakes(offset);
      if (request === generation.current) setMistakes(result);
    } catch (failure) {
      if (request === generation.current) setError({ content: errorNotice(failure, 'load your mistakes'), retry: () => loadMistakes(offset) });
    } finally {
      if (request === generation.current) { busy.current = false; setPending(false); }
    }
  }, []);

  const startMistake = useCallback(async (item: { lesson_id: string; game_id: string }): Promise<void> => {
    if (busy.current || run?.state === 'active') return;
    busy.current = true; setPending(true); setError(null);
    const request = generation.current;
    try {
      const result = await ApiClient.startPuzzleMistake(item.lesson_id);
      if (request === generation.current) {
        const opened = { ...result, game_id: item.game_id };
        setMistake(opened);
        setOpenedMistakes(current => current.some(entry => entry.moment.lesson_id === item.lesson_id) ? current : [...current, opened]);
      }
    } catch (failure) {
      if (request === generation.current) {
        setError({ content: errorNotice(failure, 'start practising this mistake'), retry: () => startMistake(item) });
        if (practiceRequest.get('lesson') === item.lesson_id) {
          try {
            const available = await ApiClient.getPuzzleModes();
            const fallback = practiceRequest.getAll('fallbackTheme').find(theme => available.themes.includes(theme));
            if (request !== generation.current) return;
            if (fallback) {
              busy.current = false;
              await start({ mode: 'theme', theme: fallback }, true);
            } else setPatternUnavailable(true);
          } catch { if (request === generation.current) setPatternUnavailable(true); }
        }
      }
    } finally {
      if (request === generation.current) { busy.current = false; setPending(false); }
    }
  }, [run?.state, practiceRequest, start]);

  useEffect(() => {
    if (mistake) openBoardAnchor(retryPanel.current);
    else (retryButton.current?.isConnected ? retryButton.current : mistakeHeading.current)?.focus();
  }, [mistake]);

  const chooseMode = (next: PuzzleMode | 'mistakes') => {
    if (busy.current || run?.state === 'active') return;
    setMode(next); setMistake(null); setError(null); setNotice('');
    setPatternUnavailable(false);
    if (next === 'mistakes') void loadMistakes();
  };

  useEffect(() => {
    if (pending || practiceStarted.current || !catalog) return;
    const lessonId = practiceRequest.get('lesson');
    const gameId = practiceRequest.get('game');
    const relatedTheme = practiceRequest.get('theme');
    const showMistakes = practiceRequest.get('mode') === 'mistakes';
    if (!lessonId && !relatedTheme && !showMistakes) return;
    if (run?.state === 'active') return;
    practiceStarted.current = true;
    if (lessonId && gameId) {
      setMode('mistakes');
      void startMistake({ lesson_id: lessonId, game_id: gameId });
    } else if (showMistakes) {
      setMode('mistakes');
      void loadMistakes();
    } else if (relatedTheme) {
      setMode('theme'); setTheme(relatedTheme);
      void start({ mode: 'theme', theme: relatedTheme }, true);
    }
  }, [pending, catalog, practiceRequest, run?.state, start, startMistake, loadMistakes]);

  const startSelected = () => mode !== 'mistakes'
    ? start({ mode, ...(mode === 'theme' ? { theme } : {}) }) : loadMistakes(mistakes?.offset ?? 0);

  const active = run?.state === 'active';
  const hintSlots = [1, 2, 3].map(step => run?.hints.find(hint => hint.step === step));
  const daily = run?.daily ?? catalog?.daily;
  const streak = run?.streak ?? catalog?.streak ?? modes?.streak;
  const showRun = run && (active || mode === run.mode);
  const emptyLibrary = !run && catalog?.status === 'empty';
  const libraryShown = emptyLibrary && mode !== 'mistakes';
  const exhaustedMode = !run && catalog?.status === 'exhausted';
  const noPuzzlesMessage = mode !== 'mistakes' && (emptyLibrary || exhaustedMode) ? 'No new puzzles here.' : '';
  const progress = typeof notice !== 'string'
    ? <p role="alert">{errorNotice(notice, 'update the puzzle', 'Check the board and try again.')}</p>
    : <>
      {active && notice ? <p aria-hidden="true">{notice}</p> : null}
      {active && run.maximum_wrong_attempts - run.wrong_attempts === 1 ? <p>Last try.</p> : null}
    </>;
  const recovery = error ? <div role="alert" className="puzzles-recovery">
    <p>{error.content}</p>
    <Button disabled={pending} onClick={() => void error.retry()}>Retry</Button>
  </div> : null;
  // The streak comes from the practice modes too, so it still shows when the daily set fails to load.
  const streakProgress = streak ? <>
    <p>Solve streak: {streak.current} · best {streak.best}</p>
    {streak.reset_reason ? <p>{STREAK_RESETS[streak.reset_reason] ?? 'Your last streak has ended.'}</p> : null}
  </> : null;
  // Until the first answer, nothing says which of the panels below belongs on the page.
  const heading = <header className="puzzles-heading">
    <h1 id="puzzles-title">Puzzles</h1>
    {pending ? <LoadingLine>Loading puzzles…</LoadingLine> : null}
  </header>;
  // Mount the live region before the first response so it can announce a change.
  const puzzleProgress = <div className="visually-hidden" role="status" aria-label="Puzzle progress">{typeof notice === 'string' && notice ? notice : noPuzzlesMessage}</div>;
  if (pending && !catalog && !error) return <Column className="puzzles-screen" aria-labelledby="puzzles-title" aria-busy="true">{heading}{puzzleProgress}</Column>;
  return <Column className="puzzles-screen" aria-labelledby="puzzles-title" aria-busy={pending}>
    {heading}
    {puzzleProgress}
    {showRun || libraryShown ? null : <p>Find the best move in positions from real games. Your opponent’s last move is marked on the board.</p>}
    <Panel className={`puzzles-setup working-controls${showRun || (mode === 'mistakes' && !pending && !error) ? ' puzzles-setup--running' : ''}`} aria-label="Puzzle controls">
      {!libraryShown && puzzleImport?.desktop && (puzzleImport.state.status === 'running' || puzzleImport.state.status === 'cancelling')
        ? <section className="puzzles-library" aria-label="Puzzle library"><PuzzleLibraryControls /></section> : null}
      {libraryShown ? <section className="puzzles-library" aria-labelledby="puzzle-library-title">
        <h2 id="puzzle-library-title">Get puzzles</h2>
        <p aria-hidden="true">{noPuzzlesMessage}</p>
        {puzzleImport?.desktop ? <PuzzleLibraryControls /> : <p><a href={browserUpdateStatus.downloadUrl}>Get the desktop app</a></p>}
        <div className="puzzles-actions">
          {puzzleImport?.desktop ? null : <Button disabled={pending} onClick={() => void startSelected()}>Check for puzzles</Button>}
          <Button disabled={pending} onClick={() => chooseMode('mistakes')}>Practise mistakes from your games</Button>
        </div>
      </section> : null}
      {active || libraryShown ? null : <fieldset className="puzzles-modes" disabled={pending}>
        <legend className="visually-hidden">Practice mode</legend>
        <div className="mode-rail">
        {([['daily', 'Daily'], ['theme', 'Theme'], ['mistakes', 'Your mistakes'], ['streak', 'Solve streak']] as const).map(([value, label]) =>
          <label key={value}><input type="radio" name="puzzle-mode" checked={mode === value} onChange={() => chooseMode(value)} /> {label}</label>)}
        </div>
        {mode === 'theme' ? <label className="puzzles-theme">Theme
          <select value={theme} onChange={event => setTheme(event.target.value)} disabled={!modes?.themes.length}>
            {!modes?.themes.length ? <option value="">No themes available</option> : null}
            {themeGroups(modes?.themes ?? []).map(({ group, themes }) => <optgroup key={group} label={group}>
              {themes.map(({ key, label }) => <option key={key} value={key}>{label}</option>)}
            </optgroup>)}
          </select>
        </label> : null}
      </fieldset>}
      {!showRun && mode !== 'mistakes' && catalog && !emptyLibrary && !exhaustedMode ? <div className="puzzles-start">
        <Button variant="primary" disabled={pending || (mode === 'theme' && !theme)} onClick={() => void startSelected()}>Start {mode === 'streak' ? 'solve streak' : mode}</Button>
      </div> : null}
      {modesError ? <p role="alert">{modesError}</p> : null}
      {!showRun ? <>
        {exhaustedMode || libraryShown ? null : progress}
        {recovery}
        {exhaustedMode && mode !== 'mistakes' ? <section className="working-controls__section">
          <p aria-hidden="true">{noPuzzlesMessage}</p>
          <Button variant="primary" disabled={pending || (mode === 'theme' && !theme)} onClick={() => void startSelected()}>Check for puzzles</Button>
        </section> : null}
      </> : null}
          {patternUnavailable ? <p role="status">No related puzzle is available. <AppLink path="/puzzles" onNavigate={onNavigate}>Try Daily puzzles</AppLink></p> : null}
    </Panel>
    {showRun ? <PuzzleRound key={run.run_id} run={run} baseline={baseline?.runId === run.run_id ? baseline : null} pending={pending} needsRefresh={needsRefresh}
      next={active ? null : <Button variant="primary" disabled={pending} onClick={() => void startSelected()}>{run.mode === 'streak' && run.state !== 'solved' ? 'Start a new streak' : 'Next puzzle'}</Button>}
      onMove={move => mutate('move', move)}
      onRunChange={updated => setRun(current => current?.run_id === run.run_id ? updated : current)}>
        {active ? <h2 className="study-task">{run.fen.split(' ')[1] === 'b' ? 'Black' : 'White'} to move</h2> : null}
        {active ? <p className="visually-hidden">{lastMoveText(run.fen, run.played_moves.at(-1) ?? run.setup)}</p> : null}
        {progress}
        {recovery}
        {active || run.hint_step > 0 ? <section className="puzzles-hints working-controls__section" aria-label="Puzzle hints">
          <Button variant={active ? 'primary' : 'secondary'} disabled={pending || !active || needsRefresh || run.hint_step >= 3} onClick={() => void mutate('hint')}>Show hint</Button>
          {hintSlots.map((hint, index) => <div key={index} role="status" aria-atomic="true">
            {hint ? <><h3>Hint {hint.step}</h3>
            {hint.step !== 3 ? <p className="study-hint">{hint.text}</p> : <ol>{hint.candidates.map(candidate => <li key={candidate.move}>
              <strong>Solution: {candidate.san}</strong>
              {candidate.reasons.length ? <ul>{candidate.reasons.map((reason, index) => <li key={index}><strong>{reason.tier === 'principle' ? 'Principle' : 'Tactic'}:</strong> {reason.description}</li>)}</ul> : <p>This is the move from the original game.</p>}
              {candidate.line.length > 1 && <details><summary>Show solution line</summary><p>{sanLine(hint.fen, candidate.line)}</p></details>}
            </li>)}</ol>}</> : null}
          </div>)}
        </section> : null}
        {active ? <div className="puzzles-actions study-next"><Button disabled={pending || needsRefresh} onClick={() => void mutate('abandon')}>Give up</Button></div> : null}
    </PuzzleRound> : null}
    {mode === 'mistakes' && !active ? <Panel className="puzzles-mistakes working-controls" aria-label="Your mistakes">
      <h2 ref={mistakeHeading} tabIndex={-1}>Your mistakes</h2>
      {mistakes ? <>
        {!mistakes.items.length ? <p>No mistakes to practise yet. <AppLink path="/games" onNavigate={onNavigate}>Review a game</AppLink></p> : <ul className="puzzles-mistake-list">{mistakes.items.map(item => <li key={item.lesson_id}>
          <strong id={`mistake-name-${item.lesson_id}`}>{mistakeName(skillLabel(item.diagnosis, mistakes.skill_names), item.provisional)}</strong>
          <span><AppLink path={`/games/${encodeURIComponent(item.game_id)}/analysis?ply=${item.ply}`} onNavigate={onNavigate}>Review move {Math.ceil(item.ply / 2)}</AppLink>{item.attempts_remaining === 0 ? ' · No tries left' : ''}</span>
          <Button disabled={pending || item.attempts_remaining === 0} aria-describedby={`mistake-name-${item.lesson_id}`}
            aria-expanded={mistake?.moment.lesson_id === item.lesson_id}
            aria-controls={openedMistakes.some(entry => entry.moment.lesson_id === item.lesson_id) ? `mistake-${item.lesson_id}` : undefined}
            onClick={event => { retryButton.current = event.currentTarget; void startMistake(item); }}>Retry move {Math.ceil(item.ply / 2)}</Button>
        </li>)}</ul>}
        {mistakes.items.some(item => item.provisional) ? <ProvisionalNote /> : null}
        {mistakes.offset > 0 || mistakes.has_more ? <div className="puzzles-actions">
          <Button disabled={pending || mistakes.offset === 0} onClick={() => void loadMistakes(Math.max(0, mistakes.offset - mistakes.limit))}>Previous mistakes</Button>
          <Button disabled={pending || !mistakes.has_more} onClick={() => void loadMistakes(mistakes.offset + mistakes.limit)}>More mistakes</Button>
        </div> : null}
      </> : null}
    </Panel> : null}
    {openedMistakes.map(entry => <div key={entry.moment.lesson_id}
      className="puzzles-retry"
      id={`mistake-${entry.moment.lesson_id}`}
      ref={mistake?.moment.lesson_id === entry.moment.lesson_id ? retryPanel : undefined}
      data-board-anchor role="region" aria-label={`Retry move ${Math.ceil(entry.moment.ply / 2)}`} tabIndex={-1}
      hidden={mode !== 'mistakes' || mistake?.moment.lesson_id !== entry.moment.lesson_id}
      onKeyDown={event => { if (event.key === 'Escape' && !event.defaultPrevented) setMistake(null); }}>
      <Button onClick={() => setMistake(null)}>Close retry</Button>
      <CriticalMomentReview lesson={entry.moment.lesson} evidence={entry.moment}
        visible={mode === 'mistakes' && mistake?.moment.lesson_id === entry.moment.lesson_id}
        opportunityId={entry.moment.lesson_id} sessionId={entry.session_id}
        initialAttemptsUsed={entry.moment.attempts_used} initialAttemptsRemaining={entry.moment.attempts_remaining}
        onAttemptRecorded={used => setMistakes(current => current ? { ...current, items: current.items.map(item =>
          item.lesson_id === entry.moment.lesson_id ? { ...item, attempts_remaining: Math.max(0, entry.moment.attempts_used + entry.moment.attempts_remaining - used) } : item) } : null)}
        onComplete={() => setMistake(null)} />
    </div>)}
    {libraryShown ? null : <>
    {daily ? <Panel className="puzzles-summary" aria-label="Daily puzzle practice">
      <h2>Daily puzzle practice</h2>
        {!showRun ? <p>{daily.rated_count > 0 ? `Puzzle rating: ${Math.round(daily.rating)} after ${daily.rated_count} ${daily.rated_count === 1 ? 'puzzle' : 'puzzles'}` : 'No rated puzzles yet.'}</p> : null}
        {streakProgress}
      </Panel> : streak ? <Panel className="puzzles-summary" aria-label="Solve streak progress">{streakProgress}</Panel> : null}
    <Rules>
      <p>Only Daily puzzles you have not played before count towards your rating.</p>
      <p>Solve one without a hint to raise your rating.</p>
      <p>A hint, an explanation, three wrong moves or giving up lowers it.</p>
      <p>Solve a Solve streak puzzle without a hint to extend your streak.</p>
      <p>A hint, an explanation, three wrong moves or giving up ends your streak.</p>
    </Rules>
    </>}
  </Column>;
}
