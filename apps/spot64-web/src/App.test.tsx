import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest';
import { act, render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { renderToString } from 'react-dom/server';
import App from './App';
import { ApiClient } from './api/client';
import { FoundationsApi } from './api/foundations';
import type { LessonSpec, PlaySessionRead, TrainingSessionRead, UnitRead } from './api/types';
import { makeGameReview } from './components/review.test-fixtures';
import { onboardingFixture, strengthFixture } from './components/strength.test-fixtures';
import { insightsFixture } from './components/profile.test-fixtures';
import { mistakeRates, recurrenceReport } from './components/mistakeRates.test-fixtures';

const studyPlaySession = (gameId: string): PlaySessionRead => ({
  id: 'session-52', player_id: 'player-1', game_id: gameId, status: 'active',
  coach_mode: false, assistance_modes: [], opponent_config: {}, player_color: 'white',
  clock: null, clock_config: null, opponent_move: null, pgn: '', result: null, sparring: null,
});

vi.mock('./api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api/client')>();
  return {
    ...actual,
    ApiClient: {
      ...actual.ApiClient,
      getBots: vi.fn().mockResolvedValue([]),
      getPlayerOnboarding: vi.fn(),
      updatePlayerOnboarding: vi.fn(),
      setPlayerBotChoice: vi.fn(),
      getPlayerStrength: vi.fn(),
      getTrainingSession: vi.fn(),
      getPlayerProfile: vi.fn().mockResolvedValue({ player_id: 'player-1', rating: 1500, display_name: null }),
      getPlayerProgress: vi.fn(),
      getPlayerConcepts: vi.fn(),
      getPatternRecurrence: vi.fn(),
      getPlayerPatterns: vi.fn(),
      getPlayerInsights: vi.fn(),
      getPlayerHabit: vi.fn().mockResolvedValue({
        utc_day: '2026-11-13', goal: 3, qualifying_solves: 0, remaining: 3,
        pending_goal: null, pending_effective_day: null, current_streak: 0, best_streak: 0,
        reset_at: '2026-11-14T00:00:00Z', day_status: 'in_progress', days: [], targets: [],
        supply: { remaining_daily_slots: 8, eligible_lesson_retries: 0, extra_modes_available: false },
        evidence_limits: 'Server-unhinted puzzles; app-reported lesson hints.',
      }),
      getGameReview: vi.fn(),
      getGameAnalysisStatus: vi.fn().mockResolvedValue({ status: 'not_analysed' }),
      getPlayerGames: vi.fn(),
      getWeeklyReport: vi.fn(),
      getFamousGames: vi.fn().mockResolvedValue([]),
      getOpeningFamilies: vi.fn().mockResolvedValue([]),
      getCoachDashboard: vi.fn().mockResolvedValue({ coach_id: 'player-1', students: [] }),
      getCoachStudent: vi.fn(),
      createGame: vi.fn(),
      importOnlineGames: vi.fn(),
      createAnalysisJob: vi.fn(),
      analyzePosition: vi.fn().mockRejectedValue(new actual.ApiRequestError('Engine busy. Retry shortly.', 503)),
      createPlaySession: vi.fn(),
      resignPlaySession: vi.fn(),
      getPuzzleModes: vi.fn().mockResolvedValue({ themes: [], streak: { current: 0, best: 0, reset_reason: null } }),
      getActivePuzzleRun: vi.fn().mockResolvedValue({
        status: 'empty', run: null, message: 'Import puzzles to begin.',
        daily: {
          utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true,
          overdue_count: 0, total: 0, completed: 0, remaining: 0,
          actual_mix: { due: 0, weak: 0, exploration: 0 }, message: '',
        }, streak: { current: 0, best: 0, reset_reason: null },
      }),
      startPuzzleRun: vi.fn().mockResolvedValue({
        status: 'empty', run: null, message: 'Import puzzles to begin.',
        daily: {
          utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true,
          overdue_count: 0, total: 0, completed: 0, remaining: 0,
          actual_mix: { due: 0, weak: 0, exploration: 0 }, message: '',
        },
      }),
    },
  };
});

beforeEach(() => {
  window.history.replaceState(null, '', '/');
  vi.clearAllMocks();
  localStorage.clear();
  localStorage.setItem('spot64_player_id', 'player-1');
  vi.mocked(ApiClient.getPlayerOnboarding).mockResolvedValue({ ...onboardingFixture, status: 'not_offered' });
  vi.mocked(ApiClient.getPlayerStrength).mockResolvedValue(strengthFixture);
  vi.mocked(ApiClient.getTrainingSession).mockResolvedValue({ session_id: 'study-1', lessons: [], contexts: {}, move_choices: {}, attempts_used: {},
    explanation_outcomes: {}, explanation_sentences: {} });
  vi.mocked(ApiClient.getGameReview).mockImplementation(async gameId => makeGameReview({
    game_id: gameId, key_moments: [], session_id: null,
  }));
  vi.mocked(ApiClient.getPlayerProgress).mockResolvedValue({ player_id: 'player-1', skills: [] });
  vi.mocked(ApiClient.getPlayerConcepts).mockResolvedValue({ player_id: 'player-1', minimum_results: 5, decay_days: 90, concepts: [] });
  vi.mocked(ApiClient.getPatternRecurrence).mockResolvedValue(recurrenceReport({
    player_id: 'player-1', mistake_rates: mistakeRates({ games: 0, moves: 0, rates: [] }),
  }));
  vi.mocked(ApiClient.getPlayerInsights).mockResolvedValue(insightsFixture);
  localStorage.setItem('spot64_player_token:player-1', 'test-token');
  vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ items: [], next_cursor: null });
  vi.mocked(ApiClient.getWeeklyReport).mockResolvedValue({
    player_id: 'player-1', games_played: 0, active_concepts_observed: 0, active_mastery: [], top_recurring_diagnosis: null,
  });
  vi.mocked(ApiClient.getPlayerPatterns).mockResolvedValue({
    player_id: 'player-1', minimum_occurrences: 3, eligible_game_count: 0, recent_game_count: 0, provisional: [], recent_mistakes: [], status: 'insufficient_data', recurring_diagnoses: [], study_units: {}, skill_moves: {},
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('App', () => {
  it('opens online imports in owned Review without submitting another analysis job', async () => {
    const gameId = '00000000-0000-4000-8000-000000000088';
    vi.mocked(ApiClient.importOnlineGames).mockResolvedValue({
      imported_count: 1, duplicate_count: 0, skipped_count: 0, message: 'Imported 1 new game.',
      games: [{ id: gameId, white: 'Alice', black: 'Bob', result: '1-0', owner_color: 'white', analysis_job_id: 'job-88' }],
    });
    vi.mocked(ApiClient.getGameAnalysisStatus).mockResolvedValue({ status: 'completed' });
    window.history.replaceState(null, '', '/import');
    render(<App />);
    expect(ApiClient.importOnlineGames).not.toHaveBeenCalled();
    fireEvent.change(await screen.findByLabelText('Username'), { target: { value: 'Alice' } });
    fireEvent.click(screen.getByRole('button', { name: 'Import online games' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Review Alice vs Bob' }));
    expect(window.location.pathname).toBe(`/games/${gameId}/analysis`);
    await waitFor(() => expect(ApiClient.getGameReview).toHaveBeenCalledWith(gameId, expect.any(AbortSignal)));
    expect(screen.getByRole('heading', { name: 'Game review' })).toBeInTheDocument();
    expect(ApiClient.createAnalysisJob).not.toHaveBeenCalled();
    expect(ApiClient.createGame).not.toHaveBeenCalled();
  });
  it('renders Today by default for a stored identity', async () => {
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Today' })).toBeInTheDocument();
  });

  it('shows separate puzzle progress on Today without starting a run and links to puzzles', async () => {
    vi.mocked(ApiClient.getActivePuzzleRun).mockResolvedValueOnce({
      status: 'idle', run: null, message: '',
      daily: {
        utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true,
        overdue_count: 4, total: 10, completed: 2, remaining: 8,
        actual_mix: { due: 4, weak: 5, exploration: 1 }, message: 'Your daily set is ready.',
      }, streak: { current: 0, best: 0, reset_reason: null },
    });
    render(<App />);
    expect(await screen.findByLabelText('Today in figures')).toHaveTextContent(/Spot64 puzzle rating1200Provisional, \d+ rated puzzles/);
    expect(screen.getByText(/2 of 10 completed.*8 remaining.*4 overdue reviews/)).toBeInTheDocument();
    expect(ApiClient.getActivePuzzleRun).toHaveBeenCalledTimes(1);
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('link', { name: 'Start puzzles' }));
    expect(window.location.pathname).toBe('/puzzles');
    await waitFor(() => expect(ApiClient.getActivePuzzleRun).toHaveBeenCalledTimes(2));
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
  });

  it('navigates to play screen and updates the URL', async () => {
    render(<App />);
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Main navigation' })).getByRole('button', { name: 'Play' }));

    expect(window.location.pathname).toBe('/play');
    expect(await screen.findByTestId('play-screen')).toBeInTheDocument();
    expect(screen.getByRole('main', { name: 'Study content' })).toHaveFocus();
    expect(screen.getByRole('main')).toHaveAttribute('tabindex', '-1');
    expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveAttribute('href', '#main-content');
    expect(document.title).toBe('Play · Spot64');
  });

  it('renders a directly addressed screen from its URL', async () => {
    window.history.replaceState({}, '', '/play');

    render(<App />);

    expect(await screen.findByTestId('play-screen')).toBeInTheDocument();
  });

  it('navigates to imported puzzles and preserves the known deep-link route', async () => {
    render(<App />);
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Main navigation' })).getByRole('button', { name: 'Puzzles' }));
    expect(window.location.pathname).toBe('/puzzles');
    expect(await screen.findByRole('heading', { name: 'Puzzles' })).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Get puzzles' })).toBeInTheDocument();
  });

  it('requires identity onboarding on the puzzles deep link instead of treating it as unknown', () => {
    localStorage.clear();
    window.history.replaceState({}, '', '/puzzles');
    render(<App />);
    expect(screen.queryByTestId('not-found')).not.toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: /display name/i })).toBeInTheDocument();
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
  });

  it('only resumes active puzzles when a stored identity opens the deep link', async () => {
    window.history.replaceState({}, '', '/puzzles');
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Puzzles' })).toBeInTheDocument();
    await waitFor(() => expect(ApiClient.getActivePuzzleRun).toHaveBeenCalledWith());
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
  });

  it('renders a game analysis screen from its deep-link URL', async () => {
    window.history.replaceState({}, '', '/games/00000000-0000-0000-0000-000000000001/analysis');

    render(<App />);

    await waitFor(() => expect(ApiClient.getGameReview).toHaveBeenCalledWith('00000000-0000-0000-0000-000000000001', expect.any(AbortSignal)));
    expect(screen.getByRole('heading', { name: 'Game review' })).toBeInTheDocument();
  });

  it('draws the phone frame of a game in its first frame, before its code or the game arrives', () => {
    vi.stubGlobal('innerWidth', 390);
    window.history.replaceState({}, '', '/games/00000000-0000-0000-0000-000000000001/analysis');
    try {
      // Markup without effects: what the first frame has before the screen can ask for anything.
      const frame = document.createElement('div');
      frame.innerHTML = renderToString(<App />);

      expect(frame.querySelector('.app-shell')).toHaveAttribute('data-board', 'true');
      expect(frame.querySelector('.board-title')).toHaveTextContent('Game review');
    } finally { vi.unstubAllGlobals(); }
  });


  it('renders not found for a malformed encoded game-analysis URL', () => {
    window.history.replaceState({}, '', '/games/%/analysis');

    render(<App />);

    expect(screen.getByTestId('not-found')).toHaveTextContent('Page not found');
  });

  it('renders not found for a non-UUID game-analysis URL', () => {
    window.history.replaceState({}, '', '/games/not-a-uuid/analysis');

    render(<App />);

    expect(screen.getByTestId('not-found')).toHaveTextContent('Page not found');
    expect(ApiClient.getGameReview).not.toHaveBeenCalled();
  });
  it('follows browser Back navigation', async () => {
    render(<App />);
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Main navigation' })).getByRole('button', { name: 'Play' }));
    await screen.findByTestId('play-screen');

    window.history.back();

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Today' })).toBeInTheDocument();
    });
  });

  it('does not revive a completed play-from-here session after review and browser Back', async () => {
    const gameId = '00000000-0000-4000-8000-000000000052';
    const playSession = studyPlaySession(gameId);
    vi.mocked(ApiClient.createGame).mockResolvedValue({ variant: 'chess',
      id: gameId, pgn: '', white: 'player-1', black: 'Stockfish', result: '*',
    });
    vi.mocked(ApiClient.createPlaySession).mockResolvedValue(playSession);
    vi.mocked(ApiClient.resignPlaySession).mockResolvedValue({ ...playSession, status: 'completed', result: '0-1' });
    window.history.replaceState({}, '', `/games/${gameId}/analysis`);
    render(<App />);
    await waitFor(() => expect(screen.getByTestId('play-from-here')).toBeEnabled());
    fireEvent.click(screen.getByTestId('play-from-here'));
    await screen.findByRole('button', { name: 'Resign' });
    fireEvent.click(screen.getByRole('button', { name: 'Resign' }));
    fireEvent.click(screen.getByRole('button', { name: 'Resign game' }));
    expect(await screen.findByTestId('game-result')).toHaveTextContent('You resign. The bot wins.');
    fireEvent.click(screen.getByRole('link', { name: 'Review game' }));
    expect(window.location.pathname).toBe(`/games/${gameId}/analysis`);
    await screen.findByRole('heading', { name: 'Game review' });
    window.history.back();
    await screen.findByTestId('start-btn');
    expect(window.location.pathname).toBe('/play');
    expect(screen.queryByRole('button', { name: 'Resign' })).not.toBeInTheDocument();
    expect(screen.queryByTestId('session-info')).not.toBeInTheDocument();
    expect(localStorage.getItem('spot64_active_play_session_id')).toBeNull();
  });

  it.each([
    ['Review', '/games'],
    ['Library', '/library'],
    ['browser Back', '/games/00000000-0000-4000-8000-000000000052/analysis'],
  ])('drops a completed play-from-here cache when leaving through %s', async (destination, path) => {
    const gameId = '00000000-0000-4000-8000-000000000052';
    const playSession = studyPlaySession(gameId);
    vi.mocked(ApiClient.createGame).mockResolvedValue({ variant: 'chess',
      id: gameId, pgn: '', white: 'player-1', black: 'Stockfish', result: '*',
    });
    vi.mocked(ApiClient.createPlaySession).mockResolvedValue(playSession);
    vi.mocked(ApiClient.resignPlaySession).mockResolvedValue({ ...playSession, status: 'completed', result: '0-1' });
    window.history.replaceState({}, '', `/games/${gameId}/analysis`);
    render(<App />);
    await waitFor(() => expect(screen.getByTestId('play-from-here')).toBeEnabled());
    fireEvent.click(screen.getByTestId('play-from-here'));
    await screen.findByRole('button', { name: 'Resign' });
    fireEvent.click(screen.getByRole('button', { name: 'Resign' }));
    fireEvent.click(screen.getByRole('button', { name: 'Resign game' }));
    await screen.findByTestId('game-result');

    if (destination === 'browser Back') {
      window.history.back();
      await waitFor(() => expect(window.location.pathname).toBe(path));
    } else {
      fireEvent.click(within(screen.getByRole('navigation', { name: 'Main navigation' }))
        .getByRole('button', { name: destination }));
      expect(window.location.pathname).toBe(path);
    }
    if (destination === 'browser Back') await screen.findByRole('heading', { name: 'Game review' });
    else await screen.findByRole('heading', { name: destination === 'Review' ? 'Your games' : 'Library' });
    expect(screen.queryByTestId('play-screen')).not.toBeInTheDocument();
    if (destination === 'browser Back') window.history.forward();
    else window.history.back();
    await screen.findByTestId('start-btn');
    expect(window.location.pathname).toBe('/play');
    expect(screen.queryByRole('button', { name: 'Resign' })).not.toBeInTheDocument();
    expect(screen.queryByTestId('session-info')).not.toBeInTheDocument();
    expect(localStorage.getItem('spot64_active_play_session_id')).toBeNull();
  });

  it('opens a Foundations unit from the path without reloading the app, and opens the path once', async () => {
    const unit: UnitRead = { id: 'hanging', title: 'Hanging pieces', concepts: [], builds_on: [], pages: [],
      checkpoint: { positions: 2, review: 0, pass_mark: 2, attempts: 3 }, state: 'ready', reason: null,
      passed_version: null, retry_from: null, open_attempt: null, practice: [], suggested: [] };
    const open = vi.spyOn(FoundationsApi, 'open').mockResolvedValue({ pack_id: 'spot64-foundations', title: 'Foundations',
      version: '1.0', sha256: 'example', state: 'verified', reason: null, licence: 'CC0-1.0', attribution: null, pages_checked: 3, pages_total: 3, units: [unit] });
    vi.spyOn(FoundationsApi, 'openUnit').mockResolvedValue({ unit_id: 'hanging', first_opened_at: '2026-01-02T12:00:00Z', last_opened_at: '2026-01-02T12:00:00Z' });
    window.history.replaceState({}, '', '/foundations');
    render(<App />);
    const link = await screen.findByRole('link', { name: unit.title });
    expect(link).toHaveAttribute('href', '/foundations?unit=hanging');
    // A plain click is handled by the app: the browser does not load the address again.
    expect(fireEvent.click(link)).toBe(false);
    expect(window.location.pathname + window.location.search).toBe('/foundations?unit=hanging');
    expect(await screen.findByRole('heading', { level: 1, name: unit.title })).toBeInTheDocument();
    expect(open).toHaveBeenCalledOnce();
  });

  it('does not add a history entry for same-path navigation', () => {
    render(<App />);
    const pushState = vi.spyOn(window.history, 'pushState');

    const nav = screen.getByRole('navigation', { name: 'Main navigation' });
    fireEvent.click(within(nav).getByRole('button', { name: 'Play' }));
    fireEvent.click(within(nav).getByRole('button', { name: 'Play' }));

    expect(pushState).toHaveBeenCalledTimes(1);
  });

  it('leaves an open Coach student through Coach in the navigation, and Back reopens them', async () => {
    vi.mocked(ApiClient.getCoachDashboard).mockResolvedValue({ coach_id: 'player-1', students: [{
      student_id: 'student-1', profile: { player_id: 'student-1', rating: 1500, display_name: 'Ana' }, linked_at: '2026-11-20T09:00:00Z',
      skills: [], strength: strengthFixture,
      patterns: { player_id: 'student-1', minimum_occurrences: 3, eligible_game_count: 0, recent_game_count: 0, provisional: [], recent_mistakes: [], status: 'insufficient_data', recurring_diagnoses: [] },
    }] });
    vi.mocked(ApiClient.getCoachStudent).mockReturnValue(new Promise(() => {}));
    window.history.replaceState(null, '', '/coach?student=student-1');
    render(<App />);
    expect(await screen.findByRole('heading', { level: 1, name: 'Ana' })).toBeInTheDocument();
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Main navigation' })).getByRole('button', { name: 'Coach' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Coach' })).toBeInTheDocument();
    expect(window.location.search).toBe('');
    window.history.back();
    expect(await screen.findByRole('heading', { level: 1, name: 'Ana' })).toBeInTheDocument();
  });

  it('leaves themed practice through Puzzles in the navigation, and Back returns to it', async () => {
    const catalog = {
      run: null, message: '',
      daily: {
        utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true,
        overdue_count: 0, total: 10, completed: 0, remaining: 10,
        actual_mix: { due: 0, weak: 0, exploration: 10 }, message: '',
      },
      streak: { current: 0, best: 0, reset_reason: null },
    };
    vi.mocked(ApiClient.getActivePuzzleRun).mockResolvedValue({ ...catalog, status: 'idle' });
    vi.mocked(ApiClient.startPuzzleRun).mockResolvedValue({ ...catalog, status: 'exhausted', message: 'No unseen fork puzzles.' });
    window.history.replaceState(null, '', '/puzzles?theme=fork');
    render(<App />);
    await waitFor(() => expect(ApiClient.startPuzzleRun).toHaveBeenCalledWith({ mode: 'theme', theme: 'fork' }));
    expect(await screen.findByRole('radio', { name: 'Theme' })).toBeChecked();

    fireEvent.click(within(screen.getByRole('navigation', { name: 'Main navigation' })).getByRole('button', { name: 'Puzzles' }));
    expect(window.location.search).toBe('');
    await waitFor(() => expect(screen.getByRole('radio', { name: 'Daily' })).toBeChecked());
    expect(ApiClient.startPuzzleRun).toHaveBeenCalledTimes(1);

    window.history.back();
    await waitFor(() => expect(ApiClient.startPuzzleRun).toHaveBeenCalledTimes(2));
    expect(ApiClient.startPuzzleRun).toHaveBeenLastCalledWith({ mode: 'theme', theme: 'fork' });
    expect(window.location.search).toBe('?theme=fork');
    await waitFor(() => expect(screen.getByRole('radio', { name: 'Theme' })).toBeChecked());
  });

  it('renders an explicit missing-route state', () => {
    window.history.replaceState(null, '', '/missing');

    render(<App />);

    expect(screen.getByTestId('not-found')).toHaveTextContent('Page not found');
  });

  it('navigates to import screen', async () => {
    render(<App />);
    fireEvent.click(screen.getByRole('button', { name: 'Library' }));
    fireEvent.click(screen.getByRole('button', { name: 'Import games' }));
    expect(await screen.findByTestId('pgn-import')).toBeInTheDocument();
  });

  it('navigates to daily training screen and loads a lesson', async () => {
    const mockLesson: LessonSpec = {
      schema_version: '0.2.0',
      lesson_id: 'lesson-1',
      source: {
        kind: 'player_game',
        fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
      },
      diagnosis: {
        primary: 'tactics.fork',
        secondary: [],
        confidence: 0.9,
        evidence_refs: []
      },
      objective: {
        type: 'find_best_move',
        instruction: 'Find the winning tactic.'
      },
      interaction: {} as unknown as LessonSpec['interaction'],
      hints: [],
      explanation: {} as unknown as LessonSpec['explanation'],
      verification: {} as unknown as LessonSpec['verification'],
      mastery: {} as unknown as LessonSpec['mastery']
    };

    const training = Promise.withResolvers<TrainingSessionRead>();
    vi.spyOn(ApiClient, 'getTrainingSession').mockReturnValue(training.promise);

    render(<App />);
    fireEvent.click(within(screen.getByRole('navigation', { name: 'Main navigation' })).getByRole('button', { name: 'Train' }));
    
    expect(await screen.findByTestId('loading-indicator')).toBeInTheDocument();
    await act(async () => {
      training.resolve({
        session_id: 'session-1',
        contexts: {}, move_choices: {},
        attempts_used: { 'lesson-1': 0 },
        explanation_outcomes: {}, explanation_sentences: {},
        lessons: [mockLesson],
      });
    });
    
    await waitFor(() => {
      expect(screen.getByTestId('lesson-instruction')).toBeInTheDocument();
    });
    
    expect(screen.getByText('Find the winning tactic.')).toBeInTheDocument();
  });
});

it('navigates to profile screen', async () => {
  vi.spyOn(ApiClient, 'getPlayerProgress').mockResolvedValue({
    player_id: 'player-1',
    skills: [],
  });
  vi.spyOn(ApiClient, 'getPlayerPatterns').mockResolvedValue({
    player_id: 'player-1',
    minimum_occurrences: 3, eligible_game_count: 3, recent_game_count: 3, provisional: [], recent_mistakes: [],
    status: 'insufficient_data',
    recurring_diagnoses: [],
    study_units: {}, skill_moves: {},
  });

  render(<App />);
  fireEvent.click(screen.getByText('Profile'));

  await waitFor(() => {
    expect(screen.getByTestId('profile-screen')).toBeInTheDocument();
  });

});

it('asks once for a display name before creating the active player', async () => {
  localStorage.clear();
  vi.mocked(ApiClient.getPlayerOnboarding).mockResolvedValue(onboardingFixture);
  const fetchMock = vi.fn().mockImplementation(async (_url: string, init: RequestInit) => {
    const player = JSON.parse(init.body as string) as { id: string; display_name: string };
    return { ok: true, json: async () => ({ ...player, preferences: {}, access_token: 'named-token' }) };
  });
  vi.stubGlobal('fetch', fetchMock);
  const view = render(<App />);
  expect(screen.getByRole('button', { name: 'Start learning' })).toBeDisabled();
  expect(fetchMock).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText('Display name'), { target: { value: '  Ada  ' } });
  fireEvent.click(screen.getByRole('button', { name: 'Start learning' }));
  await screen.findByRole('heading', { name: 'Today' });
  expect(await screen.findByRole('group', { name: 'How would you describe your chess experience?' })).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(JSON.parse(fetchMock.mock.calls[0][1].body as string)).toMatchObject({ display_name: 'Ada' });
  expect(localStorage.getItem('spot64_player_id')).toBeTruthy();
  view.unmount();
  render(<App />);
  expect(screen.queryByLabelText('Display name')).not.toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  fireEvent.click(within(screen.getByRole('navigation', { name: 'Main navigation' })).getByRole('button', { name: 'Play' }));
  const playerId = localStorage.getItem('spot64_player_id')!;
  const createdPlayer = JSON.parse(fetchMock.mock.calls[0][1].body as string) as { display_name: string };
  vi.mocked(ApiClient.getPlayerProfile).mockResolvedValueOnce({
    player_id: playerId, rating: 1500, display_name: createdPlayer.display_name,
  });
  fireEvent.click(screen.getByRole('button', { name: 'Library' }));
  fireEvent.click(screen.getByRole('button', { name: 'Import games' }));
  fireEvent.change(await screen.findByTestId('pgn-textarea'), { target: { value: '[Black "Ada"]\n\n1. e4 *' } });
  await waitFor(() => expect(screen.getByLabelText('Your side')).toHaveValue('black'));
  expect(ApiClient.getPlayerProfile).toHaveBeenCalledWith(playerId);
});

it.each([['x', 128], ['😀', 100]] as const)('validates welcome names by code point: %s', async (character, validLength) => {
  localStorage.clear();
  const fetchMock = vi.fn().mockImplementation(async (_url: string, init: RequestInit) => {
    const player = JSON.parse(init.body as string) as { id: string; display_name: string };
    return { ok: true, json: async () => ({ ...player, preferences: {}, access_token: 'named-token' }) };
  });
  vi.stubGlobal('fetch', fetchMock);
  render(<App />);
  const input = screen.getByRole('textbox', { name: 'Display name' });
  const button = screen.getByRole('button', { name: 'Start learning' });
  expect(input).not.toHaveAttribute('maxlength');
  expect(input).toHaveAccessibleDescription(/Choose a name of 1–128 characters/);
  fireEvent.change(input, { target: { value: '  ' } });
  expect(button).toBeDisabled();
  expect(screen.getByRole('alert')).toHaveTextContent('Enter a name.');
  fireEvent.change(input, { target: { value: character.repeat(129) } });
  expect(button).toBeDisabled();
  expect(screen.getByRole('alert')).toHaveTextContent('Enter at most 128 characters.');
  fireEvent.submit(input.closest('form')!);
  expect(fetchMock).not.toHaveBeenCalled();
  fireEvent.change(input, { target: { value: character.repeat(validLength) } });
  expect(button).toBeEnabled();
  fireEvent.click(button);
  await screen.findByRole('heading', { name: 'Today' });
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(JSON.parse(fetchMock.mock.calls[0][1].body as string)).toMatchObject({ display_name: character.repeat(validLength) });
});

it('keeps a failed registration on the name form without storing an identity', async () => {
  localStorage.clear();
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, statusText: 'Unavailable' }));
  render(<App />);
  fireEvent.change(screen.getByLabelText('Display name'), { target: { value: 'Ada' } });
  fireEvent.click(screen.getByRole('button', { name: 'Start learning' }));
  expect(await screen.findByRole('alert')).toHaveTextContent("Couldn't create your player profile.");
  expect(localStorage.getItem('spot64_player_id')).toBeNull();
  expect(screen.getByRole('button', { name: 'Start learning' })).toBeEnabled();
});

it('links the latest analysed game and names the most frequent mistakes, not a skill order, without codes', async () => {
  const gameId = '00000000-0000-0000-0000-000000000001';
  vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({
    items: [
      { variant: 'chess', id: '00000000-0000-0000-0000-000000000002', white: 'Newer player', black: 'Bot', result: '*', date: '', created_at: '', diagnosis_count: 0 },
      { variant: 'chess', id: gameId, white: 'Ada', black: 'Bot', result: '*', date: '', created_at: '', diagnosis_count: 1 },
    ],
    next_cursor: null,
  });
  vi.mocked(ApiClient.getWeeklyReport).mockResolvedValue({
    player_id: 'player-1', games_played: 1, active_concepts_observed: 2,
    active_mastery: [
      { concept_code: 'tactics.pin', name: 'Pin', mastery: 0.7 },
      { concept_code: 'board_awareness.hanging_piece', name: 'Hanging piece', mastery: 0.2 },
    ],
    top_recurring_diagnosis: null,
  });
  vi.mocked(ApiClient.getPlayerPatterns).mockResolvedValue({
    player_id: 'player-1', minimum_occurrences: 3, eligible_game_count: 25, recent_game_count: 20, provisional: [], status: 'no_recurring_diagnosis',
    recurring_diagnoses: [], study_units: {}, skill_moves: {},
    // Pin has the better mastery above and still comes first: the order follows the games alone.
    recent_mistakes: [{ concept: 'tactics.pin', name: 'Pin', games: 6 }, { concept: 'board_awareness.hanging_piece', name: 'Hanging piece', games: 2 }],
  });
  render(<App />);
  const skills = await screen.findByRole('heading', { name: 'Skills to practise' });
  expect(within(skills.parentElement!).getAllByRole('listitem').map(item => item.textContent)).toEqual([
    'Pin in 6 of your last 20 games', 'Hanging piece in 2 of your last 20 games',
  ]);
  expect(screen.queryByText(/board_awareness|tactics\.pin/)).not.toBeInTheDocument();
  expect(screen.getByRole('region', { name: 'Your next step' })).toBeInTheDocument();
  expect(screen.getByText('Unfinished · 1 lesson')).toBeInTheDocument();
  expect(screen.getByLabelText('Today in figures')).toHaveTextContent('Games this week1Last 7 days');
  expect(screen.getByText('Newer player vs Bot')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('link', { name: 'Review this game' }));
  expect(window.location.pathname).toBe(`/games/${gameId}/analysis`);
  await waitFor(() => expect(ApiClient.getGameReview).toHaveBeenCalledWith(gameId, expect.any(AbortSignal)));
});

it('reaches every existing screen through the grouped navigation', async () => {
  render(<App />);
  const nav = screen.getByRole('navigation', { name: 'Main navigation' });
  for (const [label, path, marker] of [
    ['Play', '/play', 'play-screen'], ['Review', '/games', 'games-list-screen'],
    ['Train', '/training', 'no-eligible-lessons'], ['Profile', '/profile', 'profile-screen'],
    ['Coach', '/coach', 'coach-dashboard'],
  ]) {
    fireEvent.click(within(nav).getByRole('button', { name: label }));
    expect(window.location.pathname).toBe(path);
    expect(await screen.findByTestId(marker)).toBeInTheDocument();
  }
  fireEvent.click(within(nav).getByRole('button', { name: 'Today' }));
  expect(window.location.pathname).toBe('/');
  expect(await screen.findByRole('heading', { name: 'Today' })).toBeInTheDocument();
  for (const [label, path, marker] of [
    ['Opening Explorer', '/explorer', 'opening-explorer'],
    ['Your repertoires', '/repertoires', 'repertoires'],
    ['Famous games', '/famous', 'famous-games-catalogue'],
    ['Import games', '/import', 'pgn-import'],
  ]) {
    fireEvent.click(within(nav).getByRole('button', { name: 'Library' }));
    fireEvent.click(screen.getByRole('button', { name: label }));
    expect(window.location.pathname).toBe(path);
    expect(await screen.findByTestId(marker)).toBeInTheDocument();
  }
  fireEvent.click(within(nav).getByRole('button', { name: 'Review' }));
  fireEvent.click(screen.getByRole('button', { name: 'Analysis Board' }));
  expect(window.location.pathname).toBe('/analysis');
  expect(await screen.findByRole('heading', { name: 'Analysis Board' })).toBeInTheDocument();
  fireEvent.click(within(screen.getByRole('navigation', { name: 'Review navigation' })).getByRole('button', { name: 'Import games' }));
  expect(window.location.pathname).toBe('/import');
  expect(await screen.findByRole('heading', { name: 'Import public online games' })).toBeInTheDocument();
  expect(within(nav).getByRole('button', { name: 'Review' })).toHaveAttribute('aria-current', 'page');
  await waitFor(() => expect(ApiClient.getFamousGames).toHaveBeenCalled());
});

it('shows not-found rather than onboarding for an unknown first-visit path', () => {
  localStorage.clear();
  window.history.replaceState(null, '', '/unknown');
  render(<App />);
  expect(screen.getByTestId('not-found')).toBeInTheDocument();
  expect(screen.queryByLabelText('Display name')).not.toBeInTheDocument();
  const today = within(screen.getByRole('navigation', { name: 'Main navigation' })).getByRole('button', { name: 'Today' });
  expect(today).toBeEnabled();
  fireEvent.click(today);
  expect(window.location.pathname).toBe('/');
  expect(screen.getByLabelText('Display name')).toBeInTheDocument();
  expect(screen.queryByTestId('not-found')).not.toBeInTheDocument();
});

it('adopts an identity stored by another tab before name submission', async () => {
  localStorage.clear();
  const fetchMock = vi.fn();
  vi.stubGlobal('fetch', fetchMock);
  render(<App />);
  fireEvent.change(screen.getByLabelText('Display name'), { target: { value: 'Ada' } });
  localStorage.setItem('spot64_player_id', 'other-tab-player');
  localStorage.setItem('spot64_player_token:other-tab-player', 'other-tab-token');
  fireEvent.click(screen.getByRole('button', { name: 'Start learning' }));
  await screen.findByRole('heading', { name: 'Today' });
  await waitFor(() => expect(ApiClient.getPlayerGames).toHaveBeenCalledWith('other-tab-player'));
  expect(localStorage.getItem('spot64_player_id')).toBe('other-tab-player');
  expect(fetchMock).not.toHaveBeenCalled();
});

it('adopts another tab’s stored identity on a storage event and removes its listener on unmount', async () => {
  localStorage.clear();
  const fetchMock = vi.fn();
  vi.stubGlobal('fetch', fetchMock);
  const addListener = vi.spyOn(window, 'addEventListener');
  const removeListener = vi.spyOn(window, 'removeEventListener');
  const view = render(<App />);
  expect(screen.getByLabelText('Display name')).toBeInTheDocument();
  const storageListener = addListener.mock.calls.find(([type]) => type === 'storage')?.[1];
  expect(storageListener).toBeTypeOf('function');
  localStorage.setItem('spot64_player_token:other-tab-player', 'other-tab-token');
  localStorage.setItem('spot64_player_id', 'other-tab-player');
  fireEvent(window, new StorageEvent('storage', {
    key: 'spot64_player_id', newValue: 'other-tab-player', storageArea: localStorage,
  }));
  await screen.findByRole('heading', { name: 'Today' });
  expect(screen.queryByLabelText('Display name')).not.toBeInTheDocument();
  await waitFor(() => expect(ApiClient.getPlayerGames).toHaveBeenCalledWith('other-tab-player'));
  expect(fetchMock).not.toHaveBeenCalled();
  expect(await screen.findByRole('heading', { name: 'Your next step' })).toBeInTheDocument();
  expect(screen.queryByRole('heading', { name: 'Your latest game' })).not.toBeInTheDocument();
  view.unmount();
  expect(removeListener).toHaveBeenCalledWith('storage', storageListener);
});
