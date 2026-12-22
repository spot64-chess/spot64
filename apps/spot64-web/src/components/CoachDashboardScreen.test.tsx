import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClient, ApiRequestError } from '../api/client';
import type { CoachDashboard, CoachStudentDetail, CoachStudentSummary, PatternRecurrenceReport } from '../api/types';
import { CoachDashboardScreen } from './CoachDashboardScreen';
import { strengthFixture } from './strength.test-fixtures';

vi.mock('../api/client', async (importOriginal) => ({
  ...await importOriginal<typeof import('../api/client')>(),
  ApiClient: {
    getCoachDashboard: vi.fn(),
    getCoachStudent: vi.fn(),
  },
  getOrCreatePlayerId: vi.fn(() => 'coach-1'),
}));

const navigations: string[] = [];

/** App's part: the address holds the open student. */
function Coach({ initial = '/coach' }: { initial?: string }) {
  const [path, setPath] = useState(initial);
  return <CoachDashboardScreen studentId={new URL(path, 'http://spot64.test').searchParams.get('student')}
    onNavigate={next => { navigations.push(next); setPath(next); }} />;
}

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
    player_id: 'student-1', minimum_occurrences: 3, eligible_game_count: 3, recent_game_count: 3, provisional: [], status: 'recurring_diagnosis',
    recent_mistakes: [{ concept: 'tactics.fork.knight', name: 'Knight fork', games: 3 }],
    recurring_diagnoses: [{
      diagnosis: 'tactics.fork.knight', name: 'Knight fork', occurrence_count: 3,
      template: 'A knight forks two pieces.', total_occurrences: 4, scored_occurrences: 3, observed_loss: 0.6,
    }],
  },
};

const newcomer: CoachStudentSummary = {
  ...student, student_id: 'student-2', profile: { player_id: 'student-2', rating: 1500, display_name: null }, skills: [],
  patterns: { player_id: 'student-2', minimum_occurrences: 3, eligible_game_count: 0, recent_game_count: 0, provisional: [], recent_mistakes: [], status: 'insufficient_data', recurring_diagnoses: [] },
};

const dashboard: CoachDashboard = { coach_id: 'coach-1', students: [student, newcomer] };

const recurrence: PatternRecurrenceReport = {
  player_id: 'student-1', minimum_games_per_period: 3, minimum_owner_moves_per_game: 20, coverage: {},
  caveat: 'Descriptive association only.',
  patterns: [{
    code: 'tactics.fork.knight', name: 'Knight fork', provisional: false, first_training_at: '2026-10-10T12:00:00Z', status: 'comparison', reason: 'Enough analysed games.',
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
  render(<Coach />);
  fireEvent.click(await screen.findByRole('button', { name: 'Ana' }));
  return screen.findByRole('heading', { level: 1, name: 'Ana' });
}

describe('CoachDashboardScreen', () => {
  beforeEach(() => {
    navigations.length = 0;
    vi.mocked(ApiClient.getCoachDashboard).mockResolvedValue(dashboard);
    vi.mocked(ApiClient.getCoachStudent).mockResolvedValue(detail);
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    vi.unstubAllGlobals();
  });

  it('lists each student in one row and loads no student details', async () => {
    render(<Coach />);
    expect(screen.getByRole('heading', { level: 1, name: 'Coach' })).toBeInTheDocument();
    const list = await screen.findByRole('region', { name: 'Your students' });
    expect(ApiClient.getCoachDashboard).toHaveBeenCalledWith('coach-1');
    const [ana, unnamed] = within(list).getAllByRole('listitem');
    expect(ana).toHaveTextContent('Most frequent mistakeKnight fork, in 3 of the last 3 games');
    expect(ana).toHaveTextContent('Recurring patternKnight fork, in 3 games');
    expect(ana).toHaveTextContent('Puzzle rating1216, still settling');
    expect(within(unnamed).getByRole('button', { name: 'Unnamed student' })).toBeInTheDocument();
    expect(unnamed).toHaveTextContent('Most frequent mistakeNot enough games yet');
    expect(unnamed).toHaveTextContent('Recurring patternNot enough analysed games');
    expect(ApiClient.getCoachStudent).not.toHaveBeenCalled();
    expect(screen.queryByText('Missed a knight fork')).not.toBeInTheDocument();
  });

  it('shows the coach code with a copy button', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } });
    render(<Coach />);
    const code = await screen.findByRole('region', { name: 'Your coach code' });
    expect(code).toHaveTextContent('coach-1');
    expect(code).toHaveTextContent('Settings → Share with a coach');
    fireEvent.click(within(code).getByRole('button', { name: 'Copy code' }));
    expect(await within(code).findByText('Coach code copied.')).toBeInTheDocument();
    expect(writeText).toHaveBeenCalledWith('coach-1');
  });

  it('says how students arrive when none share yet', async () => {
    vi.mocked(ApiClient.getCoachDashboard).mockResolvedValue({ coach_id: 'coach-1', students: [] });
    render(<Coach />);
    expect(await screen.findByText('No students share with you yet. A student appears here once they enter your coach code.')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Your coach code' })).toBeInTheDocument();
  });

  it('opens one student, worded about them, with before and after practice and folded evidence', async () => {
    const heading = await openAna();
    expect(heading).toHaveFocus();
    expect(navigations).toEqual(['/coach?student=student-1']);
    expect(ApiClient.getCoachStudent).toHaveBeenCalledWith('coach-1', 'student-1');
    expect(screen.queryByRole('region', { name: 'Your students' })).not.toBeInTheDocument();
    const skills = screen.getByRole('region', { name: 'Skills' });
    expect(within(skills).getByText("Mistakes Spot64 found in the student's last 3 analysed games:")).toBeInTheDocument();
    expect(within(skills).getByRole('row', { name: 'Knight fork 3 of 3 games' })).toBeInTheDocument();
    expect(within(skills).getByText('Also practised or seen earlier: Hanging piece.')).toBeInTheDocument();
    expect(skills).not.toHaveTextContent(/%|needs work|improving|solid|weakest|give or take/i);
    expect(screen.getByRole('region', { name: 'Recurring pattern' })).toHaveTextContent('Found in 3 games (4 moves).');
    expect(screen.queryByRole('button', { name: 'Practise this pattern' })).not.toBeInTheDocument();
    expect(screen.getByLabelText('Ratings in figures')).toHaveTextContent(/From their level: Developing/);
    const comparison = await screen.findByRole('region', { name: 'Before and after practice' });
    expect(within(comparison).getByText('35 → 5 times per 100 moves')).toBeVisible();
    fireEvent.click(within(comparison).getByText('How this is counted'));
    expect(within(comparison).getByText('3 games, 60 of their moves: 21 times.')).toBeVisible();
    expect(within(comparison).queryByRole('link', { name: 'Practise a recurring pattern' })).not.toBeInTheDocument();
    const evidence = screen.getByRole('region', { name: 'Evidence records' });
    const summary = within(evidence).getByText('Show the evidence record');
    expect(summary.closest('details')).not.toHaveAttribute('open');
    expect(within(evidence).getByText('Missed a knight fork')).not.toBeVisible();
    expect(within(evidence).getByText('Tactical motif')).toBeInTheDocument();
    expect(screen.getByTestId('coach-dashboard').textContent).not.toMatch(/\byour\b/i);
  });

  it('returns to the list with Back to all students, focus on the student\'s row', async () => {
    await openAna();
    fireEvent.click(screen.getByRole('button', { name: 'Back to all students' }));
    expect(screen.getByRole('heading', { level: 1, name: 'Coach' })).toBeInTheDocument();
    expect(navigations.at(-1)).toBe('/coach');
    expect(screen.getByRole('button', { name: 'Ana' })).toHaveFocus();
  });

  it('says so when an open student has stopped sharing, and reloads the list', async () => {
    vi.mocked(ApiClient.getCoachStudent).mockRejectedValueOnce(new ApiRequestError('Could not load this student: This player does not share with you', 404));
    vi.mocked(ApiClient.getCoachDashboard).mockResolvedValueOnce(dashboard).mockResolvedValueOnce({ coach_id: 'coach-1', students: [newcomer] });
    await openAna();
    expect(await screen.findByRole('alert')).toHaveTextContent('This student no longer shares with you.');
    expect(screen.getByRole('heading', { level: 1, name: 'Coach' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ana' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  });

  it('opens the student named in the address, and says when they no longer share', async () => {
    const { unmount } = render(<Coach initial="/coach?student=student-1" />);
    expect(await screen.findByRole('heading', { level: 1, name: 'Ana' })).toBeInTheDocument();
    unmount();
    render(<Coach initial="/coach?student=gone" />);
    expect(await screen.findByRole('alert')).toHaveTextContent('This student no longer shares with you.');
    expect(screen.getByRole('region', { name: 'Your students' })).toBeInTheDocument();
  });

  it('keeps the summary when the student details fail, and retries them', async () => {
    vi.mocked(ApiClient.getCoachStudent).mockRejectedValueOnce(new Error('Could not load this student: Server error'));
    await openAna();
    expect(await screen.findByText('Could not load this student: Server error')).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Knight fork/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('35 → 5 times per 100 moves')).toBeVisible();
    expect(ApiClient.getCoachStudent).toHaveBeenCalledTimes(2);
  });

  it('reports a failed student list and retries it', async () => {
    vi.mocked(ApiClient.getCoachDashboard).mockRejectedValueOnce(new Error('Could not load your students: Forbidden'));
    render(<Coach />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load your students: Forbidden');
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('button', { name: 'Ana' })).toBeInTheDocument();
  });
});
