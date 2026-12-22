import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { MistakeRates } from './MistakeRates';
import { mistakeMove, mistakeRate, mistakeRates } from './mistakeRates.test-fixtures';

const rows = () => within(screen.getByRole('table', { name: 'Mistakes, most frequent first' })).getAllByRole('row').slice(1).map(row => row.textContent);

describe('MistakeRates', () => {
  it('gives each rate with its range and what it was found in', () => {
    render(<MistakeRates report={mistakeRates({ rates: [
      mistakeRate({ code: 'a', name: 'Hanging piece', occurrences: 24, per_100_moves: 3.04, interval_95_per_100: [1.95, 4.52] }),
      mistakeRate({ code: 'b', name: 'Knight fork', games: 12, moves: 480, per_100_moves: 0.02, interval_95_per_100: [0, 0.31], occurrences: 1 }),
      mistakeRate({ code: 'c', name: 'Missed check', per_100_moves: 0, interval_95_per_100: [0, 0.46], occurrences: 0, latest_moves: [] }),
    ] })} />);
    expect(screen.getByText('How often Spot64 finds each mistake, over 20 games and 800 of your moves. Newer games count more.')).toBeVisible();
    expect(rows()).toEqual([
      'Hanging piece3.0 (1.9–4.5)24 in 800 moves, 20 games',
      'Knight fork<0.1 (0.0–0.3)1 in 480 moves, 12 games',
      'Missed check0.0 (0.0–0.5)0 in 800 moves, 20 games',
    ]);
    expect(screen.queryByRole('region', { name: 'Where Missed check showed up' })).not.toBeInTheDocument();
  });

  it('says what one type is missing beside the others’ rates', () => {
    render(<MistakeRates report={mistakeRates({ rates: [
      mistakeRate({ code: 'a', name: 'Hanging piece' }),
      mistakeRate({ code: 'b', name: 'Knight fork', games: 2, moves: 90, occurrences: 1, per_100_moves: null, interval_95_per_100: null }),
      mistakeRate({ code: 'c', name: 'Missed check', games: 4, moves: 80, occurrences: 0, per_100_moves: null, interval_95_per_100: null, latest_moves: [] }),
    ] })} />);
    expect(rows().slice(1)).toEqual(['Knight forkNot enough yet: 2 of 3 games1 in 90 moves, 2 games', 'Missed checkNot enough yet: 80 of 100 moves0 in 80 moves, 4 games']);
  });

  it('says once that there is not enough data for any rate, and still opens the mistakes found', () => {
    const early = { games: 1, moves: 34, per_100_moves: null, interval_95_per_100: null };
    render(<MistakeRates report={mistakeRates({ games: 1, moves: 34, rates: [
      mistakeRate({ ...early, code: 'a', name: 'Knight fork', occurrences: 2 }),
      mistakeRate({ ...early, code: 'b', name: 'Missed check', occurrences: 0, latest_moves: [] }),
    ] })} />);
    expect(screen.getByText('Not enough yet: how often a mistake happens needs 3 games and 100 of your moves. So far there is 1 game and 34 moves.')).toBeVisible();
    const table = screen.getByRole('table', { name: 'Mistakes found so far' });
    expect(within(table).getAllByRole('row').slice(1).map(row => row.textContent)).toEqual(['Knight fork2 in 34 moves, 1 game']);
    expect(screen.getByRole('link', { name: 'Move 6 as Black, Nf1, against arion_6' })).toBeVisible();
  });

  it('opens each mistake at its move, and says when a date is the day the game was added', () => {
    const onNavigate = vi.fn();
    render(<MistakeRates onNavigate={onNavigate} report={mistakeRates({ rates: [mistakeRate({ occurrences: 45, latest_moves: [
      mistakeMove(), mistakeMove({ game_id: 'game-2', ply: 13, move_number: 7, san: 'Nf2', dated_by: 'added', loss: null }),
    ] })] })} />);
    const region = screen.getByRole('region', { name: 'Where Knight fork showed up' });
    const link = within(region).getByRole('link', { name: 'Move 6 as Black, Nf1, against arion_6' });
    expect(within(region).getAllByRole('listitem').map(item => item.textContent)).toEqual([
      'Move 6 as Black, Nf1, against arion_6 · 13 Nov 2026 · winning chances −28%',
      'Move 7 as Black, Nf2, against arion_6 · added 13 Nov 2026',
    ]);
    expect(region).toHaveTextContent('The newest 2 of 45.');
    fireEvent.click(link);
    expect(onNavigate).toHaveBeenCalledWith('/games/game-1/analysis?ply=11');
  });

  it('keeps every type reachable, with three open', () => {
    render(<MistakeRates report={mistakeRates({ rates: ['A', 'B', 'C', 'D'].map(name => mistakeRate({ code: name, name })) })} />);
    for (const name of ['A', 'B', 'C']) expect(screen.getByRole('region', { name: `Where ${name} showed up` })).toBeVisible();
    fireEvent.click(screen.getByText('Where other mistakes showed up'));
    expect(screen.getByRole('region', { name: 'Where D showed up' })).toBeVisible();
  });

  it('names the games it leaves out, and never reads missing evidence as zero', () => {
    render(<MistakeRates report={mistakeRates({
      dated_by: { start: 17, added: 1 }, left_out: { duplicate: 1, helped_or_unfinished: 1, not_fully_analysed: 2 }, rates: [mistakeRate({ unreadable_games: 2 })],
    })} />);
    fireEvent.click(screen.getByText('How this works'));
    expect(screen.getByText('1 game has no date, so Spot64 uses the day you added it.')).toBeVisible();
    expect(screen.getByText('Knight fork: 2 games can’t show whether it happened. They are left out, not counted as zero.')).toBeVisible();
    expect(screen.getByText('1 second copy of a game that is already counted')).toBeVisible();
    expect(screen.getByText('1 game played in Spot64 with the coach, without a record of help, from a position you set up, or not finished')).toBeVisible();
    expect(screen.getByText('2 games not analysed to the end, or analysed before Spot64 kept every move’s result')).toBeVisible();
  });

  it('says so when there is nothing to count, and still names what was left out', () => {
    render(<MistakeRates report={mistakeRates({ games: 0, moves: 0, dated_by: {}, left_out: { unknown_side: 3 }, rates: [] })} />);
    expect(screen.getByText('No analysed games to count yet. Analyse your games to see how often each mistake happens.')).toBeVisible();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    fireEvent.click(screen.getByText('How this works'));
    expect(screen.getByText('3 games where Spot64 doesn’t know which side you played')).toBeVisible();
  });
});
