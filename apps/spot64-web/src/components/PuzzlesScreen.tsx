import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { AppLink } from './AppLink';
import { PuzzleLibraryControls, usePuzzleImport } from './PuzzleImport';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Chess, type Square } from 'chess.js';
import { ApiClient, PuzzleConflictError } from '../api/client';
import type { PuzzleMode, PuzzleModesRead, PuzzleMistakesRead, PuzzleMistakeStartRead, PuzzlePreviewRead, PuzzleRunCreate, PuzzleRunRead, PuzzleStartRead } from '../api/types';
import { browserUpdateStatus } from '../platform';
import { PuzzleRound, type RoundBaseline } from './PuzzleRound';
import { puzzleRatingText } from './puzzleRating';
import { CriticalMomentReview } from './CriticalMomentReview';
import { openBoardAnchor } from './useBoardFit';
import './PuzzlesScreen.css';
import { skillLabel } from '../labels';
import { mistakeName, ProvisionalRule } from './provisional';
import { Column } from './Layout';
import { Button, LoadingLine, Panel, SegmentedControl } from './Primitives';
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

type StudyMode = PuzzleMode | 'mistakes';
const MODES = [
  { value: 'daily', label: 'Daily' },
  { value: 'theme', label: 'Themes' },
  { value: 'mistakes', label: 'Your mistakes' },
  { value: 'streak', label: 'Streak' },
] as const;

export function PuzzlesScreen({ onNavigate }: { onNavigate: (path: string) => void }) {
  const puzzleImport = usePuzzleImport();
  const [practiceRequest] = useState(() => new URLSearchParams(window.location.search));
  const practiceStarted = useRef(false);
  const [patternUnavailable, setPatternUnavailable] = useState(false);
  const [run, setRun] = useState<PuzzleRunRead | null>(null);
  const [preview, setPreview] = useState<PuzzlePreviewRead | null>(null);
  const [catalog, setCatalog] = useState<PuzzleStartRead | null>(null);
  const [pending, setPending] = useState(true);
  const [error, setError] = useState<{ content: ReactNode; retry: () => Promise<void> } | null>(null);
  const [notice, setNotice] = useState<string | PuzzleConflictError>('');
  const [needsRefresh, setNeedsRefresh] = useState(false);
  // Every visit opens on today's puzzle, unless a run is unfinished.
  const [mode, setMode] = useState<StudyMode>('daily');
  const [theme, setTheme] = useState('');
  const [modes, setModes] = useState<PuzzleModesRead | null>(null);
  const [modesError, setModesError] = useState<ReactNode>(null);
  const [mistakes, setMistakes] = useState<PuzzleMistakesRead | null>(null);
  const [mistake, setMistake] = useState<(PuzzleMistakeStartRead & { game_id: string }) | null>(null);
  const [openedMistakes, setOpenedMistakes] = useState<(PuzzleMistakeStartRead & { game_id: string })[]>([]);
  const retryPanel = useRef<HTMLDivElement>(null);
  const retryButton = useRef<HTMLButtonElement | null>(null);
  const mistakeHeading = useRef<HTMLHeadingElement>(null);
  const [baseline, setBaseline] = useState<(RoundBaseline & { runId: string; previewed?: true }) | null>(null);
  const busy = useRef(false);
  const generation = useRef(0);

  const start = useCallback(async (body?: PuzzleRunCreate, related = false, openingMode: StudyMode = 'daily'): Promise<void> => {
    if (busy.current) return;
    busy.current = true;
    const request = ++generation.current;
    setPending(true); setError(null);
    if (body) {
      setPatternUnavailable(false);
    }
    try {
      const opening = body ? null : await ApiClient.getPuzzleOpening(openingMode === 'daily');
      const result = body ? await ApiClient.startPuzzleRun(body) : opening!;
      if (request !== generation.current) return;
      setCatalog(result); setRun(result.run); setPreview(opening?.preview ?? null); setNeedsRefresh(false);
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
        setError({ content: errorNotice(failure, 'load the puzzle'), retry: () => start(body, related, openingMode) });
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
    if (run ? run.state !== 'active' : !preview) return;
    if (busy.current || needsRefresh) return;
    busy.current = true;
    const request = generation.current;
    setPending(true); setError(null);
    let current = run;
    try {
      if (!current && preview) {
        const started = await ApiClient.startPuzzleRun({ mode: 'daily', expected_puzzle_id: preview.puzzle_id });
        if (request !== generation.current) return;
        current = started.run;
        setCatalog(started); setPreview(null); setRun(current);
        if (!current) return;
        setMode(current.mode);
        if (current.theme) setTheme(current.theme);
        const matchesPreview = current.puzzle_id === preview.puzzle_id && current.fen === preview.fen && current.revision === 0;
        setBaseline({ runId: current.run_id, rating: current.daily.rating, streak: current.streak.current,
          previewed: matchesPreview ? true : undefined });
        // Another tab may have taken its turn while this page was showing a preview.
        if (!matchesPreview) {
          setNotice('The puzzle changed. Check the board and try again.');
          return;
        }
      }
      if (!current) return;
      const expected = { expected_cursor: current.cursor, expected_revision: current.revision };
      const next = action === 'move'
        ? await ApiClient.submitPuzzleMove(current.run_id, { ...expected, move: move! })
        : action === 'hint'
          ? await ApiClient.revealPuzzleHint(current.run_id, { ...expected, step: Math.min(3, current.hint_step + 1) as 1 | 2 | 3 })
          : await ApiClient.abandonPuzzleRun(current.run_id, expected);
      if (request !== generation.current) return;
      setRun(next);
      const committed = next.played_moves.slice(current.played_moves.length);
      const whiteToMove = current.fen.split(' ')[1] === 'w';
      const moveAnnouncements = committed.map((uci, index) => {
        const white = whiteToMove !== (index % 2 === 1);
        const promoted = uci[4] ? `, promoting to ${{ q: 'queen', r: 'rook', b: 'bishop', n: 'knight' }[uci[4] as 'q' | 'r' | 'b' | 'n']}` : '';
        return `${white ? 'White' : 'Black'} played ${uci.slice(0, 2)} to ${uci.slice(2, 4)}${promoted}.`;
      }).join(' ');
      setNotice(action === 'move' && next.wrong_attempts > current.wrong_attempts
        ? next.state === 'active' ? 'Not the solution. Try again.' : 'Not the solution.'
        : action === 'move' ? `Correct. ${moveAnnouncements}${next.state === 'active' ? ' Keep going.' : ''}` : '');
      return next;
    } catch (failure) {
      if (request !== generation.current) return;
      if (failure instanceof PuzzleConflictError) {
        setRun(failure.run);
        setNotice(failure);
      } else {
        const runId = current?.run_id;
        setError({ content: errorNotice(failure, 'update the puzzle'), retry: () => runId ? refresh(runId) : start(undefined, false, 'daily') });
        setNeedsRefresh(true);
      }
    } finally {
      if (request === generation.current) { busy.current = false; setPending(false); }
    }
  };

  const refresh = async (runId: string): Promise<void> => {
    if (busy.current) return;
    busy.current = true;
    const request = generation.current;
    setPending(true); setError(null);
    try {
      const next = await ApiClient.getPuzzleRun(runId);
      if (request !== generation.current) return;
      setRun(next); setNeedsRefresh(false);
      setNotice('');
    } catch (failure) {
      if (request === generation.current) setError({ content: errorNotice(failure, 'refresh the puzzle'), retry: () => refresh(runId) });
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
              setError(null);
              setMode('theme');
              setTheme(fallback);
            } else setPatternUnavailable(true);
          } catch { if (request === generation.current) setPatternUnavailable(true); }
        }
      }
    } finally {
      if (request === generation.current) { busy.current = false; setPending(false); }
    }
  }, [run?.state, practiceRequest]);

  useEffect(() => {
    if (mistake) openBoardAnchor(retryPanel.current);
    else (retryButton.current?.isConnected ? retryButton.current : mistakeHeading.current)?.focus();
  }, [mistake]);

  const noThemes = mode === 'theme' && modes?.themes.length === 0;
  const chooseMode = (next: StudyMode) => {
    if (busy.current || run?.state === 'active') return;
    setMode(next); setMistake(null); setError(null); setNotice(''); setNeedsRefresh(false);
    setPatternUnavailable(false);
    if (next === 'mistakes') void loadMistakes();
    else if (next === 'daily' || catalog?.status === 'exhausted') void start(undefined, false, next);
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
    } else if (relatedTheme) {
      setMode('theme'); setTheme(relatedTheme);
    } else {
      setMode('mistakes');
      void loadMistakes();
    }
  }, [pending, catalog, practiceRequest, run?.state, start, startMistake, loadMistakes]);

  const startSelected = () => mode !== 'mistakes'
    ? start({ mode, ...(mode === 'theme' ? { theme } : {}) }, mode === 'theme' && (
      practiceRequest.get('theme') === theme || practiceRequest.getAll('fallbackTheme').includes(theme)))
    : loadMistakes(mistakes?.offset ?? 0);

  const position = run ?? preview;
  const active = run?.state === 'active';
  const showRound = position && (run ? active || mode === run.mode : mode === 'daily');
  const playing = showRound && (!run || active);
  const hintStep = run?.hint_step ?? 0;
  const daily = run?.daily ?? catalog?.daily;
  const streak = run?.streak ?? catalog?.streak ?? modes?.streak;
  const libraryShown = !showRound && mode !== 'mistakes' && catalog?.status === 'empty';
  const exhaustedMode = !showRound && mode !== 'mistakes' && catalog?.status === 'exhausted';
  const noPuzzlesMessage = libraryShown ? 'No puzzles yet.' : exhaustedMode ? 'No new puzzles here.' : '';
  const imported = puzzleImport?.state.status === 'succeeded' && (puzzleImport.state.summary?.accepted ?? 0) > 0;
  useEffect(() => {
    if (imported && libraryShown) void start(undefined, false, mode);
  }, [imported, libraryShown, mode, start]);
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
  const rules = !libraryShown && catalog ? <Rules>
    <p>Only Daily puzzles you have not played before count towards your rating.</p>
    <p>Solve one without a hint to raise your rating or extend your streak.</p>
    <p>A hint, an explanation, three wrong moves or giving up lowers your rating or ends your streak.</p>
    <p>Showing the solution ends the puzzle.</p>
    {mode === 'daily' && daily ? <p>{daily.rated_count > 0
      ? `Puzzle rating: ${puzzleRatingText(daily.rating, daily.rated_count, daily.provisional)}`
      : 'No rated puzzles yet.'}</p> : null}
    {mode === 'streak' && streak?.reset_reason ? <p>{STREAK_RESETS[streak.reset_reason] ?? 'Your last streak has ended.'}</p> : null}
    {mode === 'mistakes' && mistakes?.items.some(item => item.provisional) ? <ProvisionalRule /> : null}
    {playing ? <Button disabled={pending || needsRefresh} onClick={() => void mutate('abandon')}>Give up</Button> : null}
  </Rules> : null;
  return <Column className="puzzles-screen" aria-labelledby="puzzles-title" aria-busy={pending}>
    <header className="puzzles-heading"><h1 id="puzzles-title">Puzzles</h1>
      {pending ? <LoadingLine>Loading puzzles…</LoadingLine> : null}
    </header>
    <SegmentedControl className="study-modes" label="Practice mode" options={MODES} value={mode} onChange={chooseMode} disabled={pending || active} />
    <div className="visually-hidden" role="status" aria-label="Puzzle progress">{typeof notice === 'string' && notice ? notice : noPuzzlesMessage}</div>
    {mode === 'streak' && streak ? <p className="puzzles-streak">Streak: {streak.current} · Best: {streak.best}</p> : null}
    {!showRound && mode !== 'mistakes' && (catalog || error) ? <Panel className="working-controls puzzles-setup" aria-label="Puzzle controls">
      {recovery}
      {libraryShown ? <div className="puzzles-library">
        <p aria-hidden="true">{noPuzzlesMessage}</p>
        {puzzleImport?.desktop ? <PuzzleLibraryControls />
          : <a className="btn btn--primary" href={browserUpdateStatus.downloadUrl}>Get the desktop app</a>}
      </div> : <>
        {noThemes ? <p>These puzzles have no themes.</p> : mode === 'theme' ? <label className="puzzles-theme">Theme
          <select value={theme} onChange={event => setTheme(event.target.value)} disabled={pending || !modes?.themes.length}>
            {themeGroups(modes?.themes ?? []).map(({ group, themes }) => <optgroup key={group} label={group}>
              {themes.map(({ key, label }) => <option key={key} value={key}>{label}</option>)}
            </optgroup>)}
          </select>
        </label> : null}
        {mode === 'theme' && modesError ? <p role="alert">{modesError}</p> : null}
        {exhaustedMode ? <p aria-hidden="true">{noPuzzlesMessage}</p> : null}
        {noThemes ? <Button variant="primary" disabled={pending} onClick={() => chooseMode('daily')}>Open today’s puzzle</Button>
          : catalog && !error ? <Button variant="primary" disabled={pending || (mode === 'theme' && !theme)}
          onClick={() => void (mode === 'daily' ? start(undefined, false, mode) : startSelected())}>
          {exhaustedMode || mode === 'daily' ? 'Check for puzzles' : mode === 'theme' ? 'Start theme' : 'Start streak'}
        </Button> : null}
      </>}
    </Panel> : null}
    {showRound ? <PuzzleRound key={run && !(baseline?.runId === run.run_id && baseline.previewed) ? run.run_id : position.puzzle_id} position={position} run={run}
      baseline={run && baseline?.runId === run.run_id ? baseline : null} pending={pending} needsRefresh={needsRefresh}
      next={playing ? null : <Button variant="primary" disabled={pending} onClick={() => void startSelected()}>{run?.mode === 'streak' && run.state !== 'solved' ? 'Start a new streak' : 'Next puzzle'}</Button>}
      rules={rules}
      onMove={move => mutate('move', move)}
      onAbandon={() => mutate('abandon')}
      onRunChange={updated => setRun(current => current?.run_id === updated.run_id ? updated : current)}
      hint={<Button disabled={pending || needsRefresh || hintStep >= 3} onClick={() => void mutate('hint')}>Hint</Button>}>
        {playing ? <h2 className="study-task">{position.fen.split(' ')[1] === 'b' ? 'Black' : 'White'} to move</h2> : null}
        {active ? <p className="visually-hidden">{lastMoveText(run.fen, run.played_moves.at(-1) ?? run.setup)}</p> : null}
        {progress}
        {recovery}
        {run?.hints.length ? <section className="puzzles-hints working-controls__section" aria-label="Puzzle hints" role="status">
          {run.hints.map(hint => <div key={hint.step}>
            <h3>Hint {hint.step}</h3>
            {hint.step !== 3 ? <p className="study-hint">{hint.text}</p> : <ol>{hint.candidates.map(candidate => <li key={candidate.move}>
              <strong>Solution: {candidate.san}</strong>
              {candidate.reasons.length ? <ul>{candidate.reasons.map((reason, index) => <li key={index}><strong>{reason.tier === 'principle' ? 'Principle' : 'Tactic'}:</strong> {reason.description}</li>)}</ul> : <p>This is the move from the original game.</p>}
              {candidate.line.length > 1 && <details><summary>Show solution line</summary><p>{sanLine(hint.fen, candidate.line)}</p></details>}
            </li>)}</ol>}
          </div>)}
        </section> : null}
    </PuzzleRound> : null}
    {patternUnavailable ? <p role="status">No related puzzle is available. <Button onClick={() => chooseMode('daily')}>Try Daily puzzles</Button></p> : null}
    {mode === 'mistakes' && !active ? <Panel className="puzzles-mistakes working-controls" aria-label="Your mistakes">
      <h2 ref={mistakeHeading} tabIndex={-1}>Your mistakes</h2>
      {recovery}
      {mistakes ? <>
        {mistakes.excluded.resting > 0 ? <p>{mistakes.excluded.resting === 1 ? '1 lesson rests' : `${mistakes.excluded.resting} lessons rest`} until your second test. <AppLink path="/training" onNavigate={onNavigate}>See the resting ideas in Train</AppLink></p> : null}
        {!mistakes.items.length ? mistakes.excluded.resting > 0 ? null : <p>No mistakes to practise yet. <AppLink path="/games" onNavigate={onNavigate}>Review a game</AppLink></p> : <ul className="puzzles-mistake-list">{mistakes.items.map(item => <li key={item.lesson_id}>
          <strong id={`mistake-name-${item.lesson_id}`}>{mistakeName(skillLabel(item.diagnosis, mistakes.skill_names), item.provisional)}</strong>
          <span><AppLink path={`/games/${encodeURIComponent(item.game_id)}/analysis?ply=${item.ply}`} onNavigate={onNavigate}>Review move {Math.ceil(item.ply / 2)}</AppLink>{item.attempts_remaining === 0 ? ' · No tries left' : ''}</span>
          <Button disabled={pending || item.attempts_remaining === 0} aria-describedby={`mistake-name-${item.lesson_id}`}
            aria-expanded={mistake?.moment.lesson_id === item.lesson_id}
            aria-controls={openedMistakes.some(entry => entry.moment.lesson_id === item.lesson_id) ? `mistake-${item.lesson_id}` : undefined}
            onClick={event => { retryButton.current = event.currentTarget; void startMistake(item); }}>Retry move {Math.ceil(item.ply / 2)}</Button>
        </li>)}</ul>}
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
      <CriticalMomentReview lesson={entry.moment.lesson} evidence={entry.moment} playedMove={entry.played_move}
        provisional={entry.moment.provisional}
        visible={mode === 'mistakes' && mistake?.moment.lesson_id === entry.moment.lesson_id}
        opportunityId={entry.moment.lesson_id} sessionId={entry.session_id}
        initialAttemptsUsed={entry.moment.attempts_used} initialAttemptsRemaining={entry.moment.attempts_remaining}
        onAttemptRecorded={used => setMistakes(current => current ? { ...current, items: current.items.map(item =>
          item.lesson_id === entry.moment.lesson_id ? { ...item, attempts_remaining: Math.max(0, entry.moment.attempts_used + entry.moment.attempts_remaining - used) } : item) } : null)}
        onComplete={() => setMistake(null)} />
    </div>)}
    {!showRound ? rules : null}
  </Column>;
}
