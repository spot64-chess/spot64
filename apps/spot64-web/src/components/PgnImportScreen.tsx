import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useState, useRef, useEffect } from 'react';
import { ApiClient, DuplicateGameError, ensurePlayerAuthorization, getOrCreatePlayerId, getStoredPlayerId } from '../api/client';
import type { GameLearningSessionRead, LessonSpec, OnlineGameImportResponse, OnlineGameSource } from '../api/types';
import { CriticalMomentReview } from './CriticalMomentReview';
import { playerDisplayName, skillLabel } from '../labels';
import { mistakeName, ProvisionalNote } from './provisional';
import { Button, Panel } from './Primitives';
import './PgnImportScreen.css';
import { variantLabel } from '../variants';

interface PgnImportScreenProps {
  onExploreAnalysis?: (gameId: string) => void;
  onOpenGame?: (gameId: string) => void;
}

/** Explanation wording before a session loads. */
const NO_WORDING = { explanation_outcomes: {}, explanation_sentences: {}, played_moves: {} };

/** What an online import did, and why some games were not added. */
function importSummary({ imported_count: added, duplicate_count: known, skipped_count: skipped }: OnlineGameImportResponse): string {
  if (added + known + skipped === 0) return 'No games found.';
  return [`${added} ${added === 1 ? 'game' : 'games'} added.`, known ? `${known} already in Your Games.` : '',
    skipped ? `${skipped} skipped: not standard chess.` : ''].filter(Boolean).join(' ');
}

export function PgnImportScreen({ onExploreAnalysis, onOpenGame }: PgnImportScreenProps) {
  const [source, setSource] = useState<OnlineGameSource>('lichess');
  const [username, setUsername] = useState('');
  const [maxGames, setMaxGames] = useState('10');
  const [onlinePending, setOnlinePending] = useState(false);
  const onlineInFlight = useRef(false);
  const [onlineError, setOnlineError] = useState<ReactNode>(null);
  const [onlineResult, setOnlineResult] = useState<OnlineGameImportResponse | null>(null);
  const handleOnlineImport = async () => {
    if (onlineInFlight.current) return;
    const sourceName = source === 'lichess' ? 'Lichess' : 'Chess.com';
    setOnlineError(null);
    setOnlineResult(null);
    if (!/^[A-Za-z0-9_-]{2,30}$/.test(username)) {
      setOnlineError(`${sourceName}: Enter a username of 2–30 letters, digits, underscores or hyphens, not a URL.`);
      return;
    }
    const count = Number(maxGames);
    if (!/^\d+$/.test(maxGames) || !Number.isInteger(count) || count < 1 || count > 50) {
      setOnlineError('Enter a whole number of games from 1 to 50.');
      return;
    }
    onlineInFlight.current = true;
    setOnlinePending(true);
    try {
      await ensurePlayerAuthorization(getOrCreatePlayerId());
      setOnlineResult(await ApiClient.importOnlineGames({ source, username, max_games: count }));
    } catch (error: unknown) {
      setOnlineError(errorNotice(error, `import games from ${sourceName}`));
    } finally {
      onlineInFlight.current = false;
      setOnlinePending(false);
    }
  };
  const [pgn, setPgn] = useState('');
  const [ownerColor, setOwnerColor] = useState<'white' | 'black'>('white');
  const [displayName, setDisplayName] = useState<string | null>(null);
  const sideChosenManually = useRef(false);

  useEffect(() => {
    const playerId = getStoredPlayerId();
    if (playerId === null) return;
    void ApiClient.getPlayerProfile(playerId).then(profile => setDisplayName(playerDisplayName(profile.display_name))).catch(() => {});
  }, []);

  useEffect(() => {
    if (sideChosenManually.current) return;
    const playerId = getStoredPlayerId();
    const names = playerId === null ? [] : [playerId];
    if (displayName && displayName !== 'Anonymous') names.push(displayName);
    const matches = (['white', 'black'] as const).filter(color => {
      const header = color === 'white' ? 'White' : 'Black';
      const name = pgn.match(new RegExp(`\\[${header}\\s+"([^"]*)"\\]`))?.[1];
      return name !== undefined && names.includes(name);
    });
    setOwnerColor(matches.length === 1 ? matches[0] : 'white');
  }, [pgn, displayName]);
  const [error, setError] = useState<ReactNode>(null);
  // The saved copy when the pasted game is already in Your games.
  const [duplicateGameId, setDuplicateGameId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState<ReactNode>(null);
  const abortControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, []);

  const [lessons, setLessons] = useState<LessonSpec[]>([]);
  const [wording, setWording] = useState<Pick<GameLearningSessionRead, 'explanation_outcomes' | 'explanation_sentences' | 'played_moves'>>(NO_WORDING);
  const [skillNames, setSkillNames] = useState<Record<string, string>>({});
  const [provisional, setProvisional] = useState<string[]>([]);
  const [selectedLesson, setSelectedLesson] = useState<LessonSpec | null>(null);
  const [lessonSessionId, setLessonSessionId] = useState<string | null>(null);
  const [analyzedGameId, setAnalyzedGameId] = useState<string | null>(null);
  const reviewContainer = useRef<HTMLDivElement>(null);
  const reviewOpener = useRef<string | null>(null);
  const reviewButtons = useRef(new Map<string, HTMLButtonElement>());
  useEffect(() => {
    if (selectedLesson) reviewContainer.current?.focus();
    else if (reviewOpener.current) reviewButtons.current.get(reviewOpener.current)?.focus();
  }, [selectedLesson]);
  const handleImport = async () => {
    if (!pgn.trim()) return;
    
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }
    const abortController = new AbortController();
    abortControllerRef.current = abortController;
    const { signal } = abortController;

    setLoading(true);
    setError(null);
    setDuplicateGameId(null);
    setNotice(null);
    setLessons([]);
    setWording(NO_WORDING);
    
    try {
      let playerId = getOrCreatePlayerId();
      playerId = await ensurePlayerAuthorization(playerId);
      const game = await ApiClient.createGame({ pgn, player_id: playerId, owner_color: ownerColor });
      if (signal.aborted) return;
      setNotice(game.variant === 'chess' ? '1 game added.'
        : `1 game added. Spot64 doesn’t analyse ${variantLabel(game.variant)}, but you can replay the game in Your Games.`);
      if (game.variant !== 'chess') return;

      const job = await ApiClient.createAnalysisJob(game.id);
      if (signal.aborted) return;

      const currentJob = job.status === 'completed' || job.status === 'failed' ? job
        : await ApiClient.watchAnalysisJob(job.id, () => {}, signal);
      if (signal.aborted) return;

      if (currentJob.status === 'failed') {
        throw new Error('Analysis job failed');
      }

      const learningSession = await ApiClient.getLearningOpportunities(game.id);
      if (signal.aborted) return;

      const verifiedLessons = learningSession.lessons.filter(
        opportunity => opportunity.verification?.status === 'verified' || !opportunity.verification,
      );
      setLessonSessionId(learningSession.session_id);
      setAnalyzedGameId(game.id);
      setSkillNames(learningSession.skill_names);
      setProvisional(learningSession.provisional_lesson_ids);
      setLessons(verifiedLessons);
      setWording({ explanation_outcomes: learningSession.explanation_outcomes, explanation_sentences: learningSession.explanation_sentences, played_moves: learningSession.played_moves });
    } catch (e: unknown) {
      if (!signal.aborted) {
        if (e instanceof DuplicateGameError) setDuplicateGameId(e.gameId);
        setError(errorNotice(e, 'import the game'));
      }
    } finally {
      if (!signal.aborted) {
        setLoading(false);
      }
    }
  };

  if (selectedLesson !== null && lessonSessionId !== null) {
    return (
      <div className="lesson-study working-screen" ref={reviewContainer} tabIndex={-1} role="region" aria-label="Imported game lesson" onKeyDown={event => {
        if (event.key === 'Escape' && !event.defaultPrevented) setSelectedLesson(null);
      }}>
        <Button onClick={() => setSelectedLesson(null)}>Back to Import</Button>
        <CriticalMomentReview
          lesson={selectedLesson}
          playedMove={wording.played_moves?.[selectedLesson.lesson_id]}
          provisional={provisional.includes(selectedLesson.lesson_id)}
          opportunityId={selectedLesson.lesson_id}
          evidence={{
            explanation_outcome: wording.explanation_outcomes[selectedLesson.lesson_id],
            explanation_sentences: wording.explanation_sentences[selectedLesson.lesson_id],
          }}
          sessionId={lessonSessionId}
          onComplete={() => setSelectedLesson(null)}
        />
      </div>
    );
  }

  return (
    <section className="pgn-import working-screen" data-testid="pgn-import">
      <h1>Import games</h1>
      <Panel className="import-controls" aria-label="Import public online games">
        <h2>Import public online games</h2>
        <form noValidate onSubmit={event => { event.preventDefault(); void handleOnlineImport(); }}>
          <fieldset disabled={onlinePending}>
            <legend className="visually-hidden">Online source</legend>
            <label htmlFor="online-source">Source</label>
            <select id="online-source" value={source} onChange={event => setSource(event.target.value as OnlineGameSource)}>
              <option value="lichess">Lichess</option>
              <option value="chesscom">Chess.com</option>
            </select>
            <label htmlFor="online-username">Username</label>
            <input id="online-username" value={username} onChange={event => setUsername(event.target.value)} autoCapitalize="none" autoCorrect="off" spellCheck={false} aria-describedby="online-privacy" />
            <label htmlFor="online-count">Number of games</label>
            <input id="online-count" type="number" min={1} max={50} step={1} value={maxGames} onChange={event => setMaxGames(event.target.value)} />
            <p id="online-privacy">Spot64 sends this username to the site you choose.</p>
            <Button variant="primary" type="submit" disabled={onlinePending}>{onlinePending ? 'Importing online games…' : 'Import online games'}</Button>
          </fieldset>
        </form>
        {onlineError && <p className="error" role="alert">{onlineError}</p>}
        {onlineResult && (
          <>
            <div role="status">
              <p>{importSummary(onlineResult)}</p>
            </div>
            <ul>
              {onlineResult.games.map(game => (
                <li key={game.id}>
                  {game.white} vs {game.black} · {game.result} · Your side: {game.owner_color}
                  {onOpenGame && <Button variant="secondary" onClick={() => onOpenGame(game.id)} aria-label={`Review ${game.white} vs ${game.black}`}>Review</Button>}
                </li>
              ))}
            </ul>
          </>
        )}
      </Panel>
      <Panel className="import-controls" aria-label="Import your game">
      <h2>Import your game</h2>
      <p>Paste one game in PGN, or choose a PGN file.</p>
      <label className="pgn-import__file">PGN file
        <input type="file" accept=".pgn,text/plain" onChange={event => {
          const file = event.target.files?.[0];
          if (file) void file.text().then(setPgn, () => setError('The file could not be read.'));
        }} />
      </label>
      <label>Your side
        <select aria-label="Your side" value={ownerColor} onChange={e => { sideChosenManually.current = true; setOwnerColor(e.target.value as 'white' | 'black'); }}>
          <option value="white">White</option>
          <option value="black">Black</option>
        </select>
      </label>
      <label htmlFor="import-pgn">PGN game text</label>
      <textarea
        id="import-pgn"
        value={pgn}
        onChange={(e) => setPgn(e.target.value)}
        placeholder="Paste PGN here..."
        rows={10}
        cols={50}
        data-testid="pgn-textarea"
      />
      <Button variant={analyzedGameId ? 'secondary' : 'primary'} onClick={handleImport} disabled={loading || !pgn.trim()} data-testid="import-btn">
        {loading ? 'Importing...' : 'Import PGN'}
      </Button>
      
      {notice && <p role="status" data-testid="import-notice">{notice}</p>}

      {error && <div className="error" role="alert" data-testid="import-error">{error}{duplicateGameId && onOpenGame
        ? <> <Button variant="secondary" onClick={() => onOpenGame(duplicateGameId)}>Open the saved game</Button></> : null}</div>}


      {analyzedGameId && onExploreAnalysis && (
        <Button variant="primary"
          data-testid="explore-analysis-btn"
          onClick={() => onExploreAnalysis(analyzedGameId)}
        >
          Explore analysis board
        </Button>
      )}
      </Panel>
      {lessons.length > 0 && (
        <Panel data-testid="lessons-list">
          <h2>Your mistakes</h2>
          {lessons.some(lesson => provisional.includes(lesson.lesson_id)) ? <ProvisionalNote /> : null}
          <ul>
            {lessons.map(lesson => (
              <li key={lesson.lesson_id}>
                {lesson.diagnosis ? (
                  <>
                    <span className="pgn-import__lesson">{mistakeName(skillLabel(lesson.diagnosis.primary, skillNames), provisional.includes(lesson.lesson_id))}</span>
                  </>
                ) : lesson.objective.instruction}
                <Button 
                  ref={button => { if (button) reviewButtons.current.set(lesson.lesson_id, button); else reviewButtons.current.delete(lesson.lesson_id); }}
                  data-testid={`review-btn-${lesson.lesson_id}`}
                  onClick={() => { reviewOpener.current = lesson.lesson_id; setSelectedLesson(lesson); }}
                >
                  Review
                </Button>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </section>
  );
}
