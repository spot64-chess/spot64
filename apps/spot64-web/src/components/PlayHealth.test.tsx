import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ApiClient } from '../api/client';
import type { HealthHintRead, PositionHealthRead } from '../api/types';
import { savePlayHealth, savePlayHealthCounts } from '../healthPanel';
import { PlayHealth } from './PlayHealth';

const meter = { health: 0.8, level: 'good', trend: 'steady', terms: [] } as const;
const READ: PositionHealthRead = {
  fen: 'fen-1', learner: 'white', outcome: null, groups: [],
  overall: { key: 'Overall', name: 'Overall', learner: { ...meter, terms: [] }, opponent: { ...meter, terms: [] } },
};
const HINT: HealthHintRead = { fen: 'fen-1', generation: 1, assistance_modes: ['hint'] };
const onAssistance = vi.fn();
const game = (props: { sessionId?: string; fen?: string; learnerToMove?: boolean } = {}) =>
  <PlayHealth playerId="health-test" sessionId="game-1" fen="fen-1" previousFen={null} learner="white"
    learnerToMove onAssistance={onAssistance} {...props} />;
const METER = { name: 'You Overall: good' };

beforeEach(() => {
  localStorage.setItem('spot64_player_id', 'health-test');
  localStorage.setItem('spot64_player_token:health-test', 'test-token');
  savePlayHealth(true);
  savePlayHealthCounts(true);
});
afterEach(() => { savePlayHealthCounts(false); vi.restoreAllMocks(); onAssistance.mockReset(); localStorage.clear(); });

it('does not count a position whose reading fails', async () => {
  vi.spyOn(ApiClient, 'positionHealth').mockRejectedValue(new Error('Position health unavailable'));
  const record = vi.spyOn(ApiClient, 'recordHealthHint').mockResolvedValue(HINT);
  render(game());
  await screen.findByTestId('position-health-error');
  expect(screen.queryByRole('img')).toBeNull();
  expect(record).not.toHaveBeenCalled();
  expect(onAssistance).not.toHaveBeenCalled();
});

it('does not count a finished game, which has no meters', async () => {
  vi.spyOn(ApiClient, 'positionHealth').mockResolvedValue({ ...READ, outcome: 'stalemate' });
  const record = vi.spyOn(ApiClient, 'recordHealthHint').mockResolvedValue(HINT);
  render(game());
  await screen.findByTestId('position-health-outcome');
  expect(record).not.toHaveBeenCalled();
});

it('hides the meters when the counted write fails, and says why', async () => {
  vi.spyOn(ApiClient, 'positionHealth').mockResolvedValue(READ);
  vi.spyOn(ApiClient, 'recordHealthHint').mockRejectedValue(new Error('PlaySession position changed'));
  render(game());
  expect(await screen.findByTestId('position-health-error')).toHaveTextContent(/stay hidden.*PlaySession position changed/);
  expect(screen.queryByRole('img')).toBeNull();
  expect(onAssistance).not.toHaveBeenCalled();
});

it('shows the meters only after the position is recorded, and records it once', async () => {
  const write = Promise.withResolvers<HealthHintRead>();
  vi.spyOn(ApiClient, 'positionHealth').mockResolvedValue(READ);
  const record = vi.spyOn(ApiClient, 'recordHealthHint').mockReturnValue(write.promise);
  const { rerender } = render(game());
  await waitFor(() => expect(record).toHaveBeenCalledWith('game-1', 'health-test', 'fen-1'));
  expect(screen.queryByRole('img', METER)).toBeNull();
  await act(async () => write.resolve(HINT));
  expect(await screen.findByRole('img', METER)).toBeInTheDocument();
  expect(onAssistance).toHaveBeenCalledExactlyOnceWith('game-1', ['hint']);
  // The learner moves, then takes the move back.
  rerender(game({ fen: 'fen-2', learnerToMove: false }));
  rerender(game());
  await waitFor(() => expect(screen.getByTestId('position-health')).toHaveAttribute('aria-busy', 'false'));
  expect(record).toHaveBeenCalledTimes(1);
});

it('hides a reading already on screen until turning counting on has recorded it', async () => {
  savePlayHealthCounts(false);
  vi.spyOn(ApiClient, 'positionHealth').mockResolvedValue(READ);
  const write = Promise.withResolvers<HealthHintRead>();
  const record = vi.spyOn(ApiClient, 'recordHealthHint').mockReturnValue(write.promise);
  render(game());
  expect(await screen.findByRole('img', METER)).toBeInTheDocument();
  expect(record).not.toHaveBeenCalled();
  fireEvent.click(screen.getByTestId('play-health-counts'));
  await waitFor(() => expect(record).toHaveBeenCalledTimes(1));
  expect(screen.queryByRole('img', METER)).toBeNull();
  await act(async () => write.resolve(HINT));
  expect(await screen.findByRole('img', METER)).toBeInTheDocument();
});

it('does not count a position the learner left before its reading arrived', async () => {
  const late = Promise.withResolvers<PositionHealthRead>();
  vi.spyOn(ApiClient, 'positionHealth').mockReturnValueOnce(late.promise).mockResolvedValue(READ);
  const record = vi.spyOn(ApiClient, 'recordHealthHint').mockResolvedValue(HINT);
  const { rerender } = render(game());
  await waitFor(() => expect(ApiClient.positionHealth).toHaveBeenCalledTimes(1));
  rerender(game({ fen: 'fen-2', learnerToMove: false }));
  expect(await screen.findByRole('img', METER)).toBeInTheDocument();
  await act(async () => late.resolve(READ));
  expect(record).not.toHaveBeenCalled();
});

it('names the game a late reply belongs to', async () => {
  const write = Promise.withResolvers<HealthHintRead>();
  vi.spyOn(ApiClient, 'positionHealth').mockResolvedValue(READ);
  const record = vi.spyOn(ApiClient, 'recordHealthHint').mockReturnValueOnce(write.promise).mockReturnValue(new Promise(() => {}));
  const { rerender } = render(game());
  await waitFor(() => expect(record).toHaveBeenCalledTimes(1));
  rerender(game({ sessionId: 'game-2' }));
  await act(async () => write.resolve(HINT));
  expect(onAssistance).toHaveBeenCalledExactlyOnceWith('game-1', ['hint']);
});
