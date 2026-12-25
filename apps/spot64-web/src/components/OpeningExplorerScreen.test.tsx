import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { OPENING_FAMILIES_STORAGE_KEY, OpeningExplorerScreen } from './OpeningExplorerScreen';
import { ApiClient } from '../api/client';
import type { MissionCheckRead, OpeningFamilyRead } from '../api/types';

vi.mock('chessground', () => ({
  Chessground: () => ({ set: vi.fn(), destroy: vi.fn(), redrawAll: vi.fn() }),
}));

const italianLine = ['e2e4', 'e7e5', 'g1f3', 'b8c6', 'f1c4'];
const families: OpeningFamilyRead[] = [
  {
    id: 'italian', name: 'Italian Game', learner_colour: 'white', moves: ['e4', 'e5', 'Nf3', 'Nc6', 'Bc4'],
    instructional_purpose: 'Rapid development, central tension, king safety.',
    missions: [{ id: 'italian_dev_minor', description: 'Develop both minor pieces before starting an attack.' }],
  },
  {
    id: 'test_black', name: 'Black opening from the server', learner_colour: 'black', moves: ['d4', 'd5', 'c4'],
    instructional_purpose: 'Pawn tension and development.',
    missions: [{ id: 'test_tension', description: 'Maintain pawn tension.' }],
  },
];

beforeEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
  vi.spyOn(ApiClient, 'getOpeningFamilies').mockResolvedValue(families);
  vi.spyOn(ApiClient, 'checkOpeningMission').mockImplementation(async (_family, _mission, moves) => ({
    met: moves.length > italianLine.length,
    moves_after_line: moves.length - italianLine.length,
  }));
});

async function chooseItalian() {
  fireEvent.click(await screen.findByRole('button', { name: 'Italian Game' }));
  await screen.findByText('Not yet: Develop both minor pieces before starting an attack.');
}

function enterMove(move: string) {
  fireEvent.change(screen.getByLabelText('Move (UCI or SAN)'), { target: { value: move } });
  fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
}

describe('OpeningExplorerScreen', () => {
  it('loads the families from the server without creating a training session', async () => {
    const session = vi.spyOn(ApiClient, 'getTrainingSession');
    const attempt = vi.spyOn(ApiClient, 'recordLessonAttempt');
    render(<OpeningExplorerScreen />);
    expect(screen.getByRole('heading', { name: 'Opening Explorer' })).toBeInTheDocument();
    expect(await screen.findByRole('list', { name: 'Opening families' })).toBeVisible();
    expect(screen.queryByText('e2: White pawn')).not.toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Black opening from the server' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Caro-Kann Defense' })).not.toBeInTheDocument();
    await chooseItalian();
    enterMove('g8f6');
    await screen.findByText('Mission met.');
    expect(session).not.toHaveBeenCalled();
    expect(attempt).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Record mission' })).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'My repertoires' })).not.toBeInTheDocument();
  });

  it('loads the selected family and states where the line ends', async () => {
    render(<OpeningExplorerScreen />);
    await chooseItalian();
    expect(screen.getByTestId('family-details')).toBeInTheDocument();

    expect(screen.getByText('Rapid development, central tension, king safety.')).toBeInTheDocument();
    expect(screen.getByText('The Italian Game line ends here. Continue with your own moves.', { exact: false })).toBeInTheDocument();
    expect(screen.getByText('c4: White bishop')).toBeInTheDocument();
    expect(screen.getByTestId('chessground-board-san-move-list')).toHaveTextContent('3. Bc4');
  });

  it('announces rejected keyboard moves, retains focus and leaves the position unchanged', async () => {
    render(<OpeningExplorerScreen />);
    await chooseItalian();
    const entry = screen.getByLabelText('Move (UCI or SAN)');
    enterMove('e2e8');
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a legal move');
    expect(entry).toHaveFocus();
    expect(screen.getByText('c4: White bishop')).toBeInTheDocument();
    expect(screen.getByTestId('chessground-board-san-move-list')).toHaveTextContent('3. Bc4');
    expect(ApiClient.checkOpeningMission).toHaveBeenCalledTimes(1);
  });

  it('checks each position, resets to the line and follows the family colour', async () => {
    render(<OpeningExplorerScreen />);
    await chooseItalian();
    enterMove('g8f6');
    await screen.findByText('Mission met.');
    expect(ApiClient.checkOpeningMission).toHaveBeenLastCalledWith('italian', 'italian_dev_minor', [...italianLine, 'g8f6']);
    expect(screen.getByTestId('chessground-board-san-move-list')).toHaveTextContent('3... Nf6');
    expect(screen.getByText('f6: Black knight')).toBeInTheDocument();
    expect(screen.queryByText('The Italian Game line ends here. Continue with your own moves.', { exact: false })).not.toBeInTheDocument();
    enterMove('b1c3');
    await waitFor(() => expect(ApiClient.checkOpeningMission).toHaveBeenLastCalledWith('italian', 'italian_dev_minor', [...italianLine, 'g8f6', 'b1c3']));
    fireEvent.click(screen.getByRole('button', { name: 'Back to the start of the line' }));
    await screen.findByText('Not yet: Develop both minor pieces before starting an attack.');
    expect(ApiClient.checkOpeningMission).toHaveBeenLastCalledWith('italian', 'italian_dev_minor', italianLine);
    expect(screen.queryByText('f6: Black knight')).not.toBeInTheDocument();
    expect(screen.getByTestId('chessground-board-san-move-list')).toHaveTextContent('3. Bc4');
    expect(screen.getByTestId('chessground-board-san-move-list')).not.toHaveTextContent('Nf6');
    fireEvent.click(screen.getByRole('button', { name: 'Back to openings' }));
    fireEvent.click(screen.getByRole('button', { name: 'Black opening from the server' }));
    await screen.findByText('Not yet: Maintain pawn tension.');
    expect(screen.getByText('Board viewed from Black.', { exact: false })).toBeInTheDocument();
    expect(screen.getByText('c4: White pawn')).toBeInTheDocument();
  });

  it('does not let a late mission response overwrite the reset position', async () => {
    render(<OpeningExplorerScreen />);
    await chooseItalian();
    let complete: (value: MissionCheckRead) => void = () => { throw new Error('Request was not started'); };
    vi.mocked(ApiClient.checkOpeningMission).mockImplementationOnce(() => new Promise(resolve => { complete = resolve; }));
    enterMove('g8f6');
    await waitFor(() => expect(ApiClient.checkOpeningMission).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole('button', { name: 'Back to the start of the line' }));
    await screen.findByText('Not yet: Develop both minor pieces before starting an attack.');
    await act(async () => { complete({ met: true, moves_after_line: 1 }); });
    expect(screen.queryByText('Mission met.')).not.toBeInTheDocument();
    expect(screen.getByText('Not yet: Develop both minor pieces before starting an attack.')).toBeInTheDocument();
  });

  it('keeps the openings from the last visit for exploring while not connected', async () => {
    const first = render(<OpeningExplorerScreen />);
    await screen.findByRole('button', { name: 'Italian Game' });
    expect(JSON.parse(localStorage.getItem(OPENING_FAMILIES_STORAGE_KEY) ?? 'null')).toEqual(families);
    first.unmount();

    vi.mocked(ApiClient.getOpeningFamilies).mockRejectedValue(new Error('offline'));
    vi.mocked(ApiClient.checkOpeningMission).mockRejectedValue(new Error('offline'));
    render(<OpeningExplorerScreen />);
    expect(await screen.findByText('Connect to check your moves.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Italian Game' }));
    expect(await screen.findByText('Could not check the missions.')).toBeInTheDocument();
    expect(screen.getByText(/The Italian Game line ends here/)).toBeInTheDocument();
    expect(screen.queryByText('Mission met.')).not.toBeInTheDocument();

    // Still not connected: the list stays and the missions say again that they were not checked.
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(ApiClient.getOpeningFamilies).toHaveBeenCalledTimes(3));
    expect(await screen.findByText('Could not check the missions.')).toBeInTheDocument();
    expect(screen.getByText('Connect to check your moves.')).toBeInTheDocument();

    vi.mocked(ApiClient.getOpeningFamilies).mockResolvedValue(families);
    vi.mocked(ApiClient.checkOpeningMission).mockResolvedValue({ met: false, moves_after_line: 0 });
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Not yet: Develop both minor pieces before starting an attack.')).toBeInTheDocument();
    expect(screen.queryByText('Connect to check your moves.')).not.toBeInTheDocument();
    expect(screen.queryByText('Checking mission…')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  });

  it('offers to try again when no openings were saved', async () => {
    vi.mocked(ApiClient.getOpeningFamilies).mockRejectedValueOnce(new Error('offline'));
    render(<OpeningExplorerScreen />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load opening families.');
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('button', { name: 'Italian Game' })).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('does not check the earlier opening when another is chosen during a slow reload', async () => {
    localStorage.setItem(OPENING_FAMILIES_STORAGE_KEY, JSON.stringify(families));
    vi.mocked(ApiClient.getOpeningFamilies).mockRejectedValueOnce(new Error('offline'));
    render(<OpeningExplorerScreen />);
    fireEvent.click(await screen.findByRole('button', { name: 'Italian Game' }));
    await screen.findByText('Not yet: Develop both minor pieces before starting an attack.');

    let reconnect: (value: OpeningFamilyRead[]) => void = () => { throw new Error('Reload was not started'); };
    vi.mocked(ApiClient.getOpeningFamilies).mockImplementationOnce(() => new Promise(resolve => { reconnect = resolve; }));
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    fireEvent.click(screen.getByRole('button', { name: 'Back to openings' }));
    fireEvent.click(screen.getByRole('button', { name: 'Black opening from the server' }));
    await screen.findByText('Maintain pawn tension.');
    vi.mocked(ApiClient.checkOpeningMission).mockClear();
    await act(async () => { reconnect(families); });
    expect(ApiClient.checkOpeningMission).not.toHaveBeenCalled();
    expect(screen.queryByText(/Develop both minor pieces/)).not.toBeInTheDocument();
  });
});
