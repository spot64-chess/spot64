import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClient, ensurePlayerAuthorization, getOrCreatePlayerId } from '../api/client';
import { GamesListScreen } from './GamesListScreen';

vi.mock('../api/client', () => ({
  ApiClient: { getPlayerGames: vi.fn(), deleteGames: vi.fn() },
  ensurePlayerAuthorization: vi.fn(),
  getOrCreatePlayerId: vi.fn(),
}));

describe('GamesListScreen', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.mocked(getOrCreatePlayerId).mockReturnValue('player-1');
    vi.mocked(ensurePlayerAuthorization).mockResolvedValue('player-1');
  });

  it('lists every returned game and opens the selected game', async () => {
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({
      items: [{ variant: 'chess', id: 'game-1', white: 'Alice', black: 'Bob', result: '1-0', date: '2026.07.28', created_at: '2026-07-28T12:00:00Z', diagnosis_count: 2 }],
      next_cursor: null,
    });
    const onOpenGame = vi.fn();

    render(<GamesListScreen onOpenGame={onOpenGame} onImportGames={vi.fn()} />);

    await waitFor(() => expect(screen.getByRole('button', { name: /Alice vs Bob/ })).toBeInTheDocument());
    expect(screen.getByRole('button', { name: /Alice vs Bob/ }).closest('tr')).toHaveTextContent('2026');
    expect(screen.getByRole('button', { name: /Alice vs Bob/ }).closest('tr')).toHaveTextContent('2 lessons');
    expect(ApiClient.getPlayerGames).toHaveBeenCalledWith('player-1');
    fireEvent.click(screen.getByRole('button', { name: /Alice vs Bob/ }));
    expect(onOpenGame).toHaveBeenCalledWith('game-1');
  });

  it('labels a variant game as not analysed instead of counting diagnoses', async () => {
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({
      items: [
        { variant: 'crazyhouse', id: 'game-1', white: 'Alice', black: 'Bob', result: '1-0', date: '2026.07.28', created_at: '2026-07-28T12:00:00Z', diagnosis_count: 0 },
        { variant: 'Bughouse', id: 'game-2', white: 'Carol', black: 'Dan', result: '0-1', date: '2026.07.29', created_at: '2026-07-29T12:00:00Z', diagnosis_count: 0 },
      ],
      next_cursor: null,
    });
    render(<GamesListScreen onOpenGame={vi.fn()} onImportGames={vi.fn()} />);
    expect((await screen.findByRole('button', { name: /Alice vs Bob/ })).closest('tr')).toHaveTextContent('Crazyhouse, not analysed');
    expect(screen.getByRole('button', { name: /Alice vs Bob/ }).closest('tr')).not.toHaveTextContent('diagnoses');
    expect(screen.getByRole('button', { name: /Carol vs Dan/ }).closest('tr')).toHaveTextContent('Bughouse, not analysed');
  });

  it('offers a game, and an import, when there are no games yet', async () => {
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ items: [], next_cursor: null });
    const onImportGames = vi.fn();

    const onPlay = vi.fn();
    render(<GamesListScreen onOpenGame={vi.fn()} onImportGames={onImportGames} onPlay={onPlay} />);

    fireEvent.click(await screen.findByRole('link', { name: 'Play a game' }));
    expect(onPlay).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByRole('link', { name: 'Import games' }));
    expect(onImportGames).toHaveBeenCalledOnce();
  });

  it.each([
    ['2013.01.??', '2013'],
    ['????.??.??', null],
  ] as const)('does not replace partial PGN date %s with the import date', async (date, knownYear) => {
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({
      items: [{ variant: 'chess', id: 'partial-date', white: 'Alice', black: 'Bob', result: '1-0', date, created_at: '2026-11-14T12:00:00Z', diagnosis_count: 0 }],
      next_cursor: null,
    });
    render(<GamesListScreen onOpenGame={vi.fn()} onImportGames={vi.fn()} />);
    const game = (await screen.findByRole('button', { name: /Alice vs Bob/ })).closest('tr')!;
    expect(game).not.toHaveTextContent('2026');
    if (knownYear) expect(game).toHaveTextContent(knownYear);
    else expect(game).not.toHaveTextContent(/\d{4}/);
  });

  const game = (id: string, white: string, black: string, result: string, date: string, diagnosis_count = 0, variant = 'chess') =>
    ({ id, white, black, result, date, diagnosis_count, variant, created_at: '2026-07-28T12:00:00Z' });
  const names = () => screen.getAllByRole('button', { name: / vs / }).map(button => button.getAttribute('aria-label'));

  it('sorts by a column, keeps unknown dates last and says the direction', async () => {
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ next_cursor: null, items: [
      game('1', 'Bo', 'Cy', '1-0', '????.??.??'), game('2', 'Al', 'Di', '0-1', '2024.05.01'), game('3', 'Ed', 'Al', '1/2-1/2', '2026.01.??', 3),
    ] });
    render(<GamesListScreen onOpenGame={vi.fn()} onImportGames={vi.fn()} />);
    const date = await screen.findByRole('button', { name: 'Date' });
    fireEvent.click(date);
    expect(names()).toEqual(['Ed vs Al', 'Al vs Di', 'Bo vs Cy']);
    expect(screen.getByRole('columnheader', { name: 'Date' })).toHaveAttribute('aria-sort', 'descending');
    fireEvent.click(date);
    expect(names()).toEqual(['Al vs Di', 'Ed vs Al', 'Bo vs Cy']);
    fireEvent.click(screen.getByRole('button', { name: 'White' }));
    expect(names()).toEqual(['Al vs Di', 'Bo vs Cy', 'Ed vs Al']);
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }));
    expect(names()).toEqual(['Bo vs Cy', 'Al vs Di', 'Ed vs Al']);
  });

  it('filters by player, result and lessons, and loads every page first', async () => {
    vi.mocked(ApiClient.getPlayerGames)
      .mockResolvedValueOnce({ next_cursor: 'page-2', items: [game('1', 'player-1', 'José', '1-0', '2026.01.01', 1)] })
      .mockResolvedValueOnce({ next_cursor: null, items: [game('2', 'Jose', 'player-1', '1-0', '2025.01.01'), game('3', 'Al', 'Di', '*', '2025.01.01')] });
    render(<GamesListScreen onOpenGame={vi.fn()} onImportGames={vi.fn()} />);
    fireEvent.change(await screen.findByRole('searchbox'), { target: { value: 'jose' } });
    await waitFor(() => expect(names()).toEqual(['You (White) vs José', 'Jose vs You (Black)']));
    expect(ApiClient.getPlayerGames).toHaveBeenCalledTimes(2);
    expect(screen.getByRole('status')).toHaveTextContent('2 of 3 games');
    fireEvent.change(screen.getByRole('combobox', { name: 'Result' }), { target: { value: 'won' } });
    expect(names()).toEqual(['You (White) vs José']);
    fireEvent.change(screen.getByRole('combobox', { name: 'Lessons' }), { target: { value: 'without' } });
    expect(screen.getByText('No game matches these filters.')).toBeInTheDocument();
  });

  it('selects all filtered games across pages, confirms the count and dates, and reloads survivors', async () => {
    const a = game('1', 'Alice', 'Bo', '1-0', '2026.01.01');
    const b = game('2', 'Cy', 'Alice', '0-1', '2025.02.03');
    const c = game('3', 'Di', 'Ed', '*', '2025.01.01');
    vi.mocked(ApiClient.getPlayerGames)
      .mockResolvedValueOnce({ next_cursor: 'page-2', items: [a] })
      .mockResolvedValueOnce({ next_cursor: null, items: [b, c] })
      .mockResolvedValue({ next_cursor: null, items: [c] });
    vi.mocked(ApiClient.deleteGames).mockResolvedValue({ deleted_game_ids: ['1', '2'], deleted_session_ids: [] });
    const onGamesDeleted = vi.fn();
    render(<GamesListScreen onOpenGame={vi.fn()} onImportGames={vi.fn()} onGamesDeleted={onGamesDeleted} />);
    fireEvent.change(await screen.findByRole('searchbox'), { target: { value: 'Alice' } });
    const all = screen.getByRole('button', { name: 'Select all filtered games' });
    await waitFor(() => expect(all).toBeEnabled());
    fireEvent.click(all);
    expect(screen.getAllByRole('checkbox')).toHaveLength(2);
    expect(screen.getAllByRole('checkbox').every(box => (box as HTMLInputElement).checked)).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Deselect all filtered games' }));
    expect(screen.getAllByRole('checkbox').some(box => (box as HTMLInputElement).checked)).toBe(false);
    fireEvent.click(all);
    fireEvent.click(screen.getByRole('button', { name: 'Delete selected games (2)…' }));
    const dialog = screen.getByRole('dialog', { name: 'Delete 2 games?' });
    expect(dialog).toHaveAccessibleDescription(/2 games selected.*3 Feb 2025 to 1 Jan 2026/);
    expect(ApiClient.deleteGames).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(ApiClient.deleteGames).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Delete selected games (2)…' }));
    fireEvent.click(screen.getByRole('button', { name: 'Permanently delete' }));
    await waitFor(() => expect(onGamesDeleted).toHaveBeenCalledWith(['1', '2']));
    expect(ApiClient.deleteGames).toHaveBeenCalledExactlyOnceWith(['1', '2']);
    expect(await screen.findByText('2 games deleted.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }));
    expect(await screen.findByRole('button', { name: 'Di vs Ed' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Alice vs Bo/ })).not.toBeInTheDocument();
  });

  it('selects shown games, clears selection on filter change, and keeps games after a refused deletion', async () => {
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ next_cursor: null, items: [
      game('1', 'Al', 'Bo', '1-0', '2026.01.01'),
      game('2', 'Cy', 'Di', '1-0', '2026.01.02'),
    ] });
    vi.mocked(ApiClient.deleteGames).mockRejectedValue(new Error('No games were deleted'));
    render(<GamesListScreen onOpenGame={vi.fn()} onImportGames={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Select all shown games' }));
    expect(screen.getByRole('button', { name: 'Delete selected games (2)…' })).toBeEnabled();
    fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'Al' } });
    expect(screen.getByRole('button', { name: 'Delete selected games…' })).toBeDisabled();
    fireEvent.click(screen.getByRole('checkbox', { name: /Select game 1: Al vs Bo/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Delete selected games (1)…' }));
    const dialog = screen.getByRole('dialog', { name: 'Delete game?' });
    expect(dialog).toHaveAccessibleDescription(/Al vs Bo/);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Permanently delete' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('No games were deleted');
    expect(ApiClient.deleteGames).toHaveBeenCalledExactlyOnceWith(['1']);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(screen.getByRole('button', { name: 'Al vs Bo' })).toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: /Select game 1/ })).toBeChecked();
  });

  it('keeps the loaded games when a later page fails, and retries it', async () => {
    vi.mocked(ApiClient.getPlayerGames)
      .mockResolvedValueOnce({ next_cursor: 'page-2', items: [game('1', 'Al', 'Bo', '1-0', '2026.01.01')] })
      .mockRejectedValueOnce(new Error('Server busy'))
      .mockResolvedValueOnce({ next_cursor: null, items: [game('2', 'Cy', 'Di', '1-0', '2026.01.01')] });
    render(<GamesListScreen onOpenGame={vi.fn()} onImportGames={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Load more games' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Server busy');
    expect(names()).toEqual(['Al vs Bo']);
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() => expect(names()).toEqual(['Al vs Bo', 'Cy vs Di']));
  });

  it('opens a game from anywhere on its row, but not from its selection box (#251)', async () => {
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ next_cursor: null, items: [game('1', 'Al', 'Bo', '1-0', '2026.01.01'), game('2', 'Cy', 'Di', '0-1', '2026.01.02')] });
    const onOpenGame = vi.fn();
    render(<GamesListScreen onOpenGame={onOpenGame} onImportGames={vi.fn()} />);
    const row = (await screen.findByRole('button', { name: 'Cy vs Di' })).closest('tr')!;
    fireEvent.click(row.querySelector('.games-table__date')!);
    expect(onOpenGame).toHaveBeenCalledExactlyOnceWith('2');
    fireEvent.click(within(row).getByText('Di'));
    expect(onOpenGame).toHaveBeenLastCalledWith('2');
    fireEvent.click(within(row).getByRole('button', { name: 'Cy vs Di' }));
    expect(onOpenGame).toHaveBeenCalledTimes(3);
    fireEvent.click(within(row).getByRole('checkbox'));
    fireEvent.click(row.querySelector('.games-table__select')!);
    expect(onOpenGame).toHaveBeenCalledTimes(3);
    expect(within(row).getByRole('checkbox')).toBeChecked();
  });

  it('moves between the games with the keyboard', async () => {
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ next_cursor: null, items: [game('1', 'Al', 'Bo', '1-0', '2026.01.01'), game('2', 'Cy', 'Di', '1-0', '2026.01.01')] });
    render(<GamesListScreen onOpenGame={vi.fn()} onImportGames={vi.fn()} />);
    const first = await screen.findByRole('button', { name: 'Al vs Bo' });
    fireEvent.keyDown(document.body, { key: '/' });
    const search = screen.getByRole('searchbox');
    expect(search).toHaveFocus();
    fireEvent.keyDown(search, { key: 'ArrowDown' });
    expect(first).toHaveFocus();
    fireEvent.keyDown(first, { key: 'ArrowDown' });
    expect(screen.getByRole('button', { name: 'Cy vs Di' })).toHaveFocus();
    fireEvent.keyDown(document.activeElement!, { key: 'Home' });
    fireEvent.keyDown(first, { key: 'ArrowUp' });
    expect(search).toHaveFocus();
  });
});
