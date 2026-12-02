import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClient } from '../api/client';
import type { CoachDashboard, CoachStudentDetail, CoachStudentSummary, PatternRecurrenceReport } from '../api/types';
import { CoachDashboardScreen } from './CoachDashboardScreen';
import { strengthFixture } from './strength.test-fixtures';

vi.mock('../api/client', () => ({
  ApiClient: {
    getCoachDashboard: vi.fn(),
    getCoachStudent: vi.fn(),
  },
  getOrCreatePlayerId: vi.fn(() => 'coach-1'),
}));

const student: CoachStudentSummary = {
  student_id: 'student-1',
  profile: { player_id: 'student-1', rating: 1530, display_name: 'Ana' },
  linked_at: '2026-11-20T09:00:00Z',
  skills: [
    { concept: 'tactics.fork.knight', name: 'Knight fork', mastery: 0.55, uncertainty: 0.1 },
    { concept: 'tactics.hanging_piece', name: 'Hanging piece', mastery: 0.2, uncertainty: 0.05 },
  ],
  strength: strengthFixture,
  patterns: {
    player_id: 'student-1', minimum_occurrences: 3, eligible_game_count: 3, status: 'recurring_diagnosis',
    recurring_diagnoses: [{
      diagnosis: 'tactics.fork.knight', name: 'Knight fork', occurrence_count: 3, game_ids: ['game-1', 'game-2', 'game-3'],
      evidence_references: ['evidence-1'], template: 'A knight forks two pieces.', total_occurrences: 4, scored_occurrences: 3, observed_loss: 0.6,
    }],
  },
};

const newcomer: CoachStudentSummary = {
  ...student, student_id: 'student-2', profile: { player_id: 'student-2', rating: 1500, display_name: null }, skills: [],
  patterns: { player_id: 'student-2', minimum_occurrences: 3, eligible_game_count: 0, status: 'insufficient_data', recurring_diagnoses: [] },
};

const dashboard: CoachDashboard = { coach_id: 'coach-1', students: [student, newcomer] };

const recurrence: PatternRecurrenceReport = {
  player_id: 'student-1', minimum_games_per_period: 3, minimum_owner_moves_per_game: 20, coverage: {},
  caveat: 'Descriptive association only.',
  patterns: [{
    code: 'tactics.fork.knight', name: 'Knight fork', first_training_at: '2026-10-10T12:00:00Z', status: 'comparison', reason: 'Enough analysed games.',
    before: { candidate_games: 3, games: 3, owner_moves: 60, occurrences: 21, per_100_moves: 35, wilson_95_per_100: [24.16, 47.63], excluded: {} },
    after: { candidate_games: 3, games: 3, owner_moves: 60, occurrences: 3, per_100_moves: 5, wilson_95_per_100: [1.72, 13.7], excluded: {} },
  }],
};

const detail: CoachStudentDetail = {
  ...student, recurrence,
  evidence: { player_id: 'student-1', evidence_items: [{
    evidence_id: 'evidence-1', kind: 'tactical_motif', position_id: 'position-1', claim: 'Missed a knight fork',
    payload: {}, producer: { name: 'spot64', version: '1' },
  }] },
};

async function openAna() {
  render(<CoachDashboardScreen />);
  fireEvent.click(await screen.findByRole('button', { name: 'Ana' }));
  return screen.findByRole('heading', { level: 1, name: 'Ana' });
}

describe('CoachDashboardScreen', () => {
  beforeEach(() => {
    window.history.replaceState({}, '', '/coach');
    vi.mocked(ApiClient.getCoachDashboard).mockResolvedValue(dashboard);
    vi.mocked(ApiClient.getCoachStudent).mockResolvedValue(detail);
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    vi.unstubAllGlobals();
  });

  it('lists each student in one row and loads no student details', async () => {
    render(<CoachDashboardScreen />);
    expect(screen.getByRole('heading', { level: 1, name: 'Coach' })).toBeInTheDocument();
    const list = await screen.findByRole('region', { name: 'Your students' });
    expect(ApiClient.getCoachDashboard).toHaveBeenCalledWith('coach-1');
    const [ana, unnamed] = within(list).getAllByRole('listitem');
    expect(ana).toHaveTextContent('Weakest skillHanging piece (needs work)');
    expect(ana).toHaveTextContent('Recurring patternKnight fork, in 3 games');
    expect(ana).toHaveTextContent('Puzzle rating1216, still settling');
    expect(within(unnamed).getByRole('button', { name: 'Unnamed student' })).toBeInTheDocument();
    expect(unnamed).toHaveTextContent('Weakest skillNo skills yet');
    expect(unnamed).toHaveTextContent('Recurring patternNot enough analysed games');
    expect(ApiClient.getCoachStudent).not.toHaveBeenCalled();
    expect(screen.queryByText('Missed a knight fork')).not.toBeInTheDocument();
  });

  it('shows the coach code with a copy button', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } });
    render(<CoachDashboardScreen />);
    const code = await screen.findByRole('region', { name: 'Your coach code' });
    expect(code).toHaveTextContent('coach-1');
    expect(code).toHaveTextContent('Settings → Share with a coach');
    fireEvent.click(within(code).getByRole('button', { name: 'Copy code' }));
    expect(await within(code).findByText('Coach code copied.')).toBeInTheDocument();
    expect(writeText).toHaveBeenCalledWith('coach-1');
  });

  it('says how students arrive when none share yet', async () => {
    vi.mocked(ApiClient.getCoachDashboard).mockResolvedValue({ coach_id: 'coach-1', students: [] });
    render(<CoachDashboardScreen />);
    expect(await screen.findByText('No students share with you yet. A student appears here once they enter your coach code.')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Your coach code' })).toBeInTheDocument();
  });

  it('opens one student, worded about them, with before and after practice and folded evidence', async () => {
    const heading = await openAna();
    expect(heading).toHaveFocus();
    expect(window.location.search).toBe('?student=student-1');
    expect(ApiClient.getCoachStudent).toHaveBeenCalledWith('coach-1', 'student-1');
    expect(screen.queryByRole('region', { name: 'Your students' })).not.toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Hanging piece Needs work 20%/ })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Recurring pattern' })).toHaveTextContent('Found in 3 games (4 moves).');
    expect(screen.queryByRole('button', { name: 'Practise this pattern' })).not.toBeInTheDocument();
    expect(screen.getByLabelText('Ratings in figures')).toHaveTextContent(/From their level: Developing/);
    const before = await screen.findByRole('region', { name: 'Before practice' });
    expect(before).toHaveTextContent('3 games, 60 of their moves: 21 times (35.00 per 100 moves)');
    const evidence = screen.getByRole('region', { name: 'Evidence records' });
    const summary = within(evidence).getByText('Show the evidence record');
    expect(summary.closest('details')).not.toHaveAttribute('open');
    expect(within(evidence).getByText('Missed a knight fork')).not.toBeVisible();
    expect(within(evidence).getByText('Tactical motif')).toBeInTheDocument();
    expect(screen.getByTestId('coach-dashboard').textContent).not.toMatch(/\byour\b/i);
  });

  it('returns to the list with Back to all students and with the browser Back button', async () => {
    await openAna();
    fireEvent.click(screen.getByRole('button', { name: 'Back to all students' }));
    expect(screen.getByRole('heading', { level: 1, name: 'Coach' })).toBeInTheDocument();
    expect(window.location.search).toBe('');
    expect(screen.getByRole('button', { name: 'Ana' })).toHaveFocus();
    fireEvent.click(screen.getByRole('button', { name: 'Ana' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Ana' })).toBeInTheDocument();
    act(() => {
      window.history.replaceState({}, '', '/coach');
      window.dispatchEvent(new PopStateEvent('popstate'));
    });
    expect(screen.getByRole('heading', { level: 1, name: 'Coach' })).toBeInTheDocument();
  });

  it('opens the student named in the address, and says when they no longer share', async () => {
    window.history.replaceState({}, '', '/coach?student=student-1');
    const { unmount } = render(<CoachDashboardScreen />);
    expect(await screen.findByRole('heading', { level: 1, name: 'Ana' })).toBeInTheDocument();
    unmount();
    window.history.replaceState({}, '', '/coach?student=gone');
    render(<CoachDashboardScreen />);
    expect(await screen.findByRole('alert')).toHaveTextContent('This student no longer shares with you.');
    expect(screen.getByRole('region', { name: 'Your students' })).toBeInTheDocument();
  });

  it('keeps the summary when the student details fail, and retries them', async () => {
    vi.mocked(ApiClient.getCoachStudent).mockRejectedValueOnce(new Error('Could not load this student: Server error'));
    await openAna();
    expect(await screen.findByText('Could not load this student: Server error')).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Hanging piece/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('region', { name: 'Before practice' })).toBeInTheDocument();
    expect(ApiClient.getCoachStudent).toHaveBeenCalledTimes(2);
  });

  it('reports a failed student list and retries it', async () => {
    vi.mocked(ApiClient.getCoachDashboard).mockRejectedValueOnce(new Error('Could not load your students: Forbidden'));
    render(<CoachDashboardScreen />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load your students: Forbidden');
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('button', { name: 'Ana' })).toBeInTheDocument();
  });
});
