import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiClient } from '../api/client';
import type { PatternsReport } from '../api/types';
import { PatternCard } from './PatternCard';

const report: PatternsReport = {
  player_id: 'owner', eligible_game_count: 5, recent_game_count: 5, provisional: [], recent_mistakes: [], minimum_occurrences: 3, status: 'recurring_diagnosis', study_units: {}, skill_moves: {},
  recurring_diagnoses: [{ diagnosis: 'fork', name: 'Fork', template: 'Two targets attacked.', occurrence_count: 3,
    game_ids: ['one', 'two', 'three'], evidence_references: [], observed_loss: 0.75,
    scored_occurrences: 3, total_occurrences: 4, practice_themes: ['fork'],
    supporting_moves: [{ game_id: 'one', ply: 7, lesson_id: 'lesson', loss: 0.25 }] }],
};
const excluded = { no_review_schedule: 0, retired: 0, untrusted: 0, resting: 0, exhausted: 0 };
afterEach(() => vi.restoreAllMocks());

describe('PatternCard', () => {
  it('links to the unit for the displayed diagnosis, not units for other diagnoses, inside the app', () => {
    const navigate = vi.fn();
    render(<PatternCard report={{ ...report, study_units: {
      fork: [{ id: 'double-attacks-and-forks', title: 'Double attacks and forks' }],
      hanging_piece: [{ id: 'hanging-pieces', title: 'Hanging pieces' }],
    } }} onNavigate={navigate} />);
    const study = screen.getByRole('link', { name: 'Study: Double attacks and forks' });
    expect(study).toHaveAttribute('href', '/foundations?unit=double-attacks-and-forks');
    expect(screen.queryByRole('link', { name: 'Study: Hanging pieces' })).not.toBeInTheDocument();
    expect(fireEvent.click(study)).toBe(false);
    expect(navigate).toHaveBeenCalledWith('/foundations?unit=double-attacks-and-forks');
  });

  it('shows the template and support, with the cost and scored moves behind a disclosure', () => {
    render(<PatternCard report={report} />);
    expect(screen.getByText('From 5 analysed games. A pattern is the same mistake in 3 different games.')).toBeVisible();
    expect(screen.getByText('Found in 3 games (4 moves).')).toBeVisible();
    expect(screen.getByText('Two targets attacked.')).toBeVisible();
    expect(screen.getByRole('link', { name: 'Move in game 1 · winning chances −25%' })).toHaveAttribute('href', '/games/one/analysis?ply=7');
    expect(screen.getByText(/75.0 percentage points/)).not.toBeVisible();
    fireEvent.click(screen.getByText('What this can and cannot show'));
    expect(screen.getByText(/75.0 percentage points/)).toBeVisible();
    expect(screen.getByText('3 of 4 moves have a score.')).toBeVisible();
    expect(screen.getByText(/not all errors/)).toBeVisible();
  });
  it('distinguishes supporting links at the same ply without exposing record IDs', () => {
    const pattern = report.recurring_diagnoses[0];
    render(<PatternCard report={{ ...report, recurring_diagnoses: [{
      ...pattern,
      supporting_moves: [
        { game_id: 'private-first', ply: 7, lesson_id: 'first-lesson', loss: 0.25 },
        { game_id: 'private-second', ply: 7, lesson_id: 'second-lesson', loss: 0.25 },
      ],
    }] }} />);
    const links = screen.getAllByRole('link');
    expect(new Set(links.map(link => link.textContent)).size).toBe(2);
    expect(links.map(link => link.getAttribute('href'))).toEqual([
      '/games/private-first/analysis?ply=7', '/games/private-second/analysis?ply=7',
    ]);
    expect(screen.queryByText(/private-first|private-second/)).not.toBeInTheDocument();
  });
  it('joins move labels by diagnosis, game and move, and shows the rest on request', () => {
    const supporting_moves = [
      { game_id: 'one', ply: 7, lesson_id: 'lesson', loss: 0.25 },
      { game_id: 'two', ply: 7, lesson_id: 'second', loss: 0.28 },
      { game_id: 'one', ply: 9, lesson_id: 'third', loss: null },
      { game_id: 'four', ply: 17, lesson_id: 'fourth', loss: 0.1 },
    ];
    render(<PatternCard report={{ ...report, recurring_diagnoses: [{ ...report.recurring_diagnoses[0], supporting_moves }],
      study_units: {}, skill_moves: { fork: [
        { game_id: 'one', ply: 9, move_number: 5, colour: 'white', san: 'Nd5', opponent: 'Alex', loss: null },
        { game_id: 'two', ply: 7, move_number: 4, colour: 'white', san: 'Bxe5', opponent: 'Blake', loss: 0.28 },
        { game_id: 'one', ply: 7, move_number: 4, colour: 'white', san: 'Qf3', opponent: 'Alex', loss: 0.25 },
      ], pin: [{ game_id: 'four', ply: 17, move_number: 9, colour: 'white', san: 'Bb5', opponent: 'Chris', loss: 0.1 }] },
    }} />);
    expect(screen.getByRole('link', { name: 'Move 4 as White, Qf3, against Alex · winning chances −25%' })).toHaveAttribute('href', '/games/one/analysis?ply=7');
    expect(screen.getByRole('link', { name: 'Move 4 as White, Bxe5, against Blake · winning chances −28%' })).toHaveAttribute('href', '/games/two/analysis?ply=7');
    expect(screen.getByRole('link', { name: 'Move 5 as White, Nd5, against Alex' })).toHaveAttribute('href', '/games/one/analysis?ply=9');
    expect(screen.queryByRole('link', { name: /Move in game 4/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Show all 4 moves' }));
    expect(screen.getByRole('link', { name: 'Move in game 4 · winning chances −10%' })).toHaveAttribute('href', '/games/four/analysis?ply=17');
    fireEvent.click(screen.getByRole('button', { name: 'Show the first 3 moves' }));
    expect(screen.queryByRole('link', { name: /Move in game 4/ })).not.toBeInTheDocument();
  });
  it('withholds every review and practice action from coaches', () => {
    render(<PatternCard report={report} owner={false} />);
    expect(screen.getByText('Found in 3 games (4 moves).')).toBeVisible();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });
  it('does not call an unscored pattern costliest or substitute zero', () => {
    render(<PatternCard report={{ ...report, recurring_diagnoses: [{ ...report.recurring_diagnoses[0], observed_loss: null, scored_occurrences: 0 }] }} />);
    expect(screen.getByText(/Loss unavailable/)).toBeInTheDocument();
    expect(screen.queryByText(/largest total loss/)).not.toBeInTheDocument();
  });
  it('searches subsequent retry pages before choosing theme practice', async () => {
    const navigate = vi.fn();
    vi.spyOn(ApiClient, 'getPuzzleMistakes').mockResolvedValueOnce({ items: [], excluded, offset: 0, limit: 20, has_more: true, skill_names: {} })
      .mockResolvedValueOnce({ items: [{ lesson_id: 'other-same-code-lesson', game_id: 'one', ply: 7, provisional: false, attempts_remaining: 2, diagnosis: report.recurring_diagnoses[0].diagnosis }], excluded, offset: 20, limit: 20, has_more: false,
        skill_names: { [report.recurring_diagnoses[0].diagnosis]: report.recurring_diagnoses[0].name } });
    const modes = vi.spyOn(ApiClient, 'getPuzzleModes');
    render(<PatternCard report={report} onNavigate={navigate} />);
    fireEvent.click(screen.getByRole('button', { name: 'Practise this pattern' }));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith('/puzzles?lesson=other-same-code-lesson&game=one&fallbackTheme=fork'));
    expect(ApiClient.getPuzzleMistakes).toHaveBeenNthCalledWith(2, 20);
    expect(modes).not.toHaveBeenCalled();
  });
  it('routes mapped practice into an unrated theme without starting Daily', async () => {
    const navigate = vi.fn();
    vi.spyOn(ApiClient, 'getPuzzleMistakes').mockResolvedValue({ items: [], excluded, offset: 0, limit: 20, has_more: false, skill_names: {} });
    vi.spyOn(ApiClient, 'getPuzzleModes').mockResolvedValue({ themes: ['fork'], streak: { current: 0, best: 0, reset_reason: null } });
    render(<PatternCard report={report} onNavigate={navigate} />);
    fireEvent.click(screen.getByRole('button', { name: 'Practise this pattern' }));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith('/puzzles?theme=fork'));
  });
  it('offers only a plainly unrelated Daily link when related supply is absent', async () => {
    vi.spyOn(ApiClient, 'getPuzzleMistakes').mockResolvedValue({ items: [], excluded, offset: 0, limit: 20, has_more: false, skill_names: {} });
    vi.spyOn(ApiClient, 'getPuzzleModes').mockResolvedValue({ themes: [], streak: { current: 0, best: 0, reset_reason: null } });
    const start = vi.spyOn(ApiClient, 'startPuzzleRun');
    render(<PatternCard report={report} />);
    fireEvent.click(screen.getByRole('button', { name: 'Practise this pattern' }));
    expect(await screen.findByRole('link', { name: 'Daily puzzles — may be unrelated' })).toHaveAttribute('href', '/puzzles');
    expect(start).not.toHaveBeenCalled();
  });
});
