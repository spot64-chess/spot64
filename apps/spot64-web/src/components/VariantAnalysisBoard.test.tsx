import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClient, ApiRequestError, EngineUnavailableError } from '../api/client';
import * as client from '../api/client';
import type { VariantPositionRead } from '../api/types';
import { VariantAnalysisBoard } from './VariantAnalysisBoard';
// Written by the server's own variant_position() (spot64.api.variants) for these
// move lists; regenerate it from there if the endpoint changes.
import positions from './variantPositions.test-fixtures.json';

const fixtures = positions as unknown as Record<string, Record<string, VariantPositionRead>>;

describe('VariantAnalysisBoard', () => {
  beforeEach(() => {
    vi.spyOn(client, 'ensurePlayerAuthorization').mockResolvedValue('player-1');
    vi.spyOn(ApiClient, 'variantPosition').mockImplementation(async (_player, { variant, moves = [] }) => {
      const read = fixtures[variant][moves.join(' ')];
      if (!read) throw new ApiRequestError(`No fixture for ${moves.join(' ')}`, 422);
      return read;
    });
    vi.spyOn(ApiClient, 'analyzePosition').mockImplementation(async ({ fen, variant }) => ({
      fen, variant: variant ?? 'chess', lines: [],
    }));
  });
  afterEach(() => { vi.restoreAllMocks(); });

  const enter = (uci: string) => {
    fireEvent.change(screen.getByLabelText('Move (UCI)'), { target: { value: uci } });
    fireEvent.click(screen.getByRole('button', { name: 'Play move' }));
  };

  it('plays a crazyhouse drop from the pocket and asks for lines under crazyhouse', async () => {
    render(<VariantAnalysisBoard variant="crazyhouse" />);
    for (const uci of ['e2e4', 'd7d5', 'e4d5', 'd8d5']) {
      await screen.findByText(/to move\./);
      enter(uci);
    }
    const whiteHand = await screen.findByRole('group', { name: 'White pieces in hand' });
    await waitFor(() => expect(whiteHand).toHaveTextContent('pawn ×1'));
    expect(screen.getByRole('group', { name: 'Black pieces in hand' }).querySelector('button')).toBeDisabled();
    enter('p@e6');
    await screen.findByRole('button', { name: '3. P@e6' });
    expect(ApiClient.analyzePosition).toHaveBeenLastCalledWith(expect.objectContaining({ variant: 'crazyhouse' }));
    expect(screen.getByRole('group', { name: 'White pieces in hand' })).toHaveTextContent('none');
  });

  it('counts the checks each side still needs in three-check', async () => {
    render(<VariantAnalysisBoard variant="3check" />);
    for (const uci of ['e2e4', 'e7e5', 'f1c4', 'b8c6', 'c4f7']) {
      await screen.findByText(/to move\./);
      enter(uci);
    }
    await waitFor(() => expect(screen.getByTestId('remaining-checks')).toHaveTextContent('White needs 2, Black needs 3.'));
    expect(screen.getByTestId('variant-position-status')).toHaveTextContent('Black to move. Check.');
  });

  it('refuses a move that is not legal under the variant', async () => {
    render(<VariantAnalysisBoard variant="crazyhouse" />);
    await screen.findByText('White to move.');
    enter('e2e5');
    expect(await screen.findByRole('alert')).toHaveTextContent('e2e5 is not a legal Crazyhouse move here.');
    expect(ApiClient.variantPosition).toHaveBeenCalledTimes(1);
  });

  it('says which engine a variant needs, offers no Retry and keeps the board usable', async () => {
    vi.mocked(ApiClient.analyzePosition).mockRejectedValueOnce(new EngineUnavailableError(
      'Failed to analyse position: This feature is unavailable under the active engine profile.',
      { kind: 'unsupported_variant' }));
    render(<VariantAnalysisBoard variant="crazyhouse" />);
    const lines = screen.getByTestId('variant-engine-lines');
    await waitFor(() => expect(lines).toHaveTextContent('Install an engine that plays this variant, such as Fairy-Stockfish, and select its profile.'));
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull();
    enter('e2e4');
    await screen.findByText('Black to move.');
  });

  it('shows the line limit for an engine that plays the variant', async () => {
    const reason = 'The search requested 4 analysis lines, but TwoLine supports at most 2 (MultiPV).';
    vi.mocked(ApiClient.analyzePosition).mockRejectedValueOnce(new EngineUnavailableError(reason,
      { kind: 'line_limit', requested: 4, maximum: 2 }));
    render(<VariantAnalysisBoard variant="crazyhouse" />);
    const lines = within(screen.getByTestId('variant-engine-lines'));
    expect(await lines.findByRole('status')).toHaveTextContent('Your profile requests 4 lines. This engine supports up to 2.');
    expect(lines.getByText(reason)).not.toBeVisible();
    fireEvent.click(lines.getByRole('button', { name: 'Details' }));
    expect(lines.getByText(reason)).toBeVisible();
    expect(lines.queryByRole('button', { name: 'Retry' })).toBeNull();
  });

  it('offers Retry for an engine failure that may pass', async () => {
    vi.mocked(ApiClient.analyzePosition).mockRejectedValueOnce(new ApiRequestError('Failed to analyse position: Engine busy.', 503));
    render(<VariantAnalysisBoard variant="crazyhouse" />);
    fireEvent.click(await screen.findByRole('button', { name: 'Retry' }));
    await waitFor(() => expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull());
  });

  it('keeps unclassified capability diagnostics under Details', async () => {
    const diagnostic = 'The engine must honour go nodes.';
    vi.mocked(ApiClient.analyzePosition).mockRejectedValueOnce(new EngineUnavailableError(diagnostic));
    render(<VariantAnalysisBoard variant="crazyhouse" />);
    const lines = within(screen.getByTestId('variant-engine-lines'));
    expect(await lines.findByRole('status')).toHaveTextContent('Choose an engine profile that supports this feature.');
    expect(lines.getByText(diagnostic)).not.toBeVisible();
    fireEvent.click(lines.getByRole('button', { name: 'Details' }));
    expect(lines.getByText(diagnostic)).toBeVisible();
  });

  it('a move from an earlier position replaces the moves after it', async () => {
    render(<VariantAnalysisBoard variant="3check" />);
    for (const uci of ['e2e4', 'e7e5']) {
      await screen.findByText(/to move\./);
      enter(uci);
    }
    await screen.findByRole('button', { name: '1... e5' });
    fireEvent.click(screen.getByRole('button', { name: 'Previous' }));
    await screen.findByText('Black to move.');
    enter('e7e5');
    await screen.findByText('White to move.');
    expect(screen.getAllByRole('listitem').filter(item => item.closest('[aria-label="Move list"]'))).toHaveLength(2);
  });

  it('a pocket selection does not carry over to another position', async () => {
    render(<VariantAnalysisBoard variant="crazyhouse" />);
    for (const uci of ['e2e4', 'd7d5', 'e4d5', 'd8d5']) {
      await screen.findByText(/to move\./);
      enter(uci);
    }
    const whiteHand = await screen.findByRole('group', { name: 'White pieces in hand' });
    await waitFor(() => expect(whiteHand).toHaveTextContent('pawn ×1'));
    fireEvent.click(within(whiteHand).getByRole('button', { name: 'pawn ×1' }));
    expect(screen.getByText('Select a square to drop the pawn.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Previous' }));
    await screen.findByText('Black to move.');
    expect(screen.queryByText(/Select a square to drop/)).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    await screen.findByText('White to move.');
    expect(screen.getByRole('group', { name: 'White pieces in hand' }).querySelector('[aria-pressed="true"]')).toBeNull();
  });

  it('starts no engine search for a board closed while its position loads', async () => {
    let release: () => void = () => {};
    const read = vi.mocked(ApiClient.variantPosition).getMockImplementation()!;
    vi.mocked(ApiClient.variantPosition).mockImplementationOnce(async (player, body) => {
      await new Promise<void>(resolve => { release = resolve; });
      return read(player, body);
    });
    const { unmount } = render(<VariantAnalysisBoard variant="crazyhouse" />);
    await waitFor(() => expect(ApiClient.variantPosition).toHaveBeenCalledTimes(1));
    unmount();
    release();
    await new Promise(resolve => setTimeout(resolve, 0));
    expect(ApiClient.analyzePosition).not.toHaveBeenCalled();
  });

  it('reads the position and its legal moves as text, drops included', async () => {
    render(<VariantAnalysisBoard variant="crazyhouse" />);
    for (const uci of ['e2e4', 'd7d5', 'e4d5', 'd8d5']) {
      await screen.findByText(/to move\./);
      enter(uci);
    }
    await waitFor(() => expect(screen.getByRole('group', { name: 'White pieces in hand' })).toHaveTextContent('pawn ×1'));
    const pieces = screen.getByRole('list', { name: 'Pieces by square' });
    expect(within(pieces).getByText('d5: Black queen')).toBeInTheDocument();
    expect(within(pieces).getByText('e1: White king')).toBeInTheDocument();
    expect(within(pieces).queryByText(/^e2:/)).toBeNull();
    expect(screen.getByTestId('variant-legal-moves')).toHaveTextContent('P@e6');
  });

  it('lists every move of the line, by UCI until its SAN arrives', async () => {
    let release: () => void = () => {};
    render(<VariantAnalysisBoard variant="3check" />);
    for (const uci of ['e2e4', 'e7e5']) {
      await screen.findByText(/to move\./);
      enter(uci);
    }
    await screen.findByRole('button', { name: '1... e5' });
    fireEvent.click(screen.getByRole('button', { name: 'First' }));
    await screen.findByText('White to move.');
    const read = vi.mocked(ApiClient.variantPosition).getMockImplementation()!;
    vi.mocked(ApiClient.variantPosition).mockImplementationOnce(async (player, body) => {
      await new Promise<void>(resolve => { release = resolve; });
      return read(player, body);
    });
    enter('e2e4');
    const list = screen.getByRole('list', { name: 'Move list' });
    await waitFor(() => expect(list.querySelectorAll('li')).toHaveLength(1));
    expect(list).toHaveTextContent('1. e2e4');
    expect(list).not.toHaveTextContent('e5');
    release();
    await waitFor(() => expect(list).toHaveTextContent('1. e4'));
  });
});
