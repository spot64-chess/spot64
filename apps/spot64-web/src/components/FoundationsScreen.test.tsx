import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiRequestError } from '../api/client';
import { FoundationsApi } from '../api/foundations';
import { LessonPacksApi } from '../api/lessonPacks';
import type { CheckpointAttemptRead, CheckpointPositionRead, LessonRead, PathRead, ProsePageRead, UnitRead } from '../api/types';
import { FoundationsScreen } from './FoundationsScreen';

vi.mock('chessground', () => ({ Chessground: () => ({ set: vi.fn(), destroy: vi.fn(), redrawAll: vi.fn() }) }));
const fen = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const concept = { id: 'capture', name: 'Unprotected pieces', status: 'active', replaced_by: [], prefer: [] } as const;
const first = { id: 'attack', title: 'Attack and defence', concepts: [], builds_on: [], pages: [],
  checkpoint: { positions: 2, review: 0, pass_mark: 2, attempts: 3 }, state: 'ready', reason: null,
  passed_version: null, retry_from: null, open_attempt: null, practice: [], suggested: [],
} satisfies UnitRead;
const unit: UnitRead = { ...first, id: 'hanging', title: 'Hanging pieces', concepts: [{ ...concept, replaced_by: [], prefer: [] }],
  builds_on: [{ concept: { ...concept, replaced_by: [], prefer: [] }, unit_id: first.id, unit_title: first.title, passed: false }],
  pages: [
    { id: 'intro', title: 'Spot the loose piece', kind: 'prose', state: null },
    { id: 'example', title: 'Take the rook', kind: 'lesson', state: 'verified' },
  ],
  suggested: [{ diagnosis: 'missed_capture', name: 'missed capture', games: 4, provisional: false }],
};
const path: PathRead = { pack_id: 'spot64-foundations', title: 'Foundations', version: '1.0', sha256: 'example', state: 'verified', reason: null,
  licence: 'CC0-1.0', attribution: null, pages_checked: 3, pages_total: 3, units: [first, unit] };
const position: CheckpointPositionRead = { position: 0, page_id: 'position-one', fen, title: 'First move', objective: 'Play a strong opening move.',
  concepts: [], review: false, correct: null, verdict: null, move: null, accepted: [], explanation: null };
const open: CheckpointAttemptRead = { id: 'attempt', unit_id: unit.id, unit_title: unit.title, pack_version: path.version, state: 'open',
  positions: 2, correct: 0, pass_mark: 2, review: 0, started_at: '2026-01-02T12:00:00Z', finished_at: null, retry_from: null,
  current: position, answered: [], practice: [] };
const practice: CheckpointAttemptRead['practice'] = [
  { kind: 'introduction', title: 'Spot the loose piece', available: true, page_id: 'intro', theme: null },
  { kind: 'theme', title: 'fork', theme: 'fork', available: true, page_id: null },
  { kind: 'theme', title: 'mate', theme: 'mate', available: false, page_id: null },
  { kind: 'mistakes', title: 'Your mistakes', available: true, page_id: null, theme: null },
];
const packPage = { pack_id: path.pack_id, pack_title: path.title, author: 'Spot64 contributors', builtin: true, chapter_title: unit.title,
  licence: { licence: path.licence, licence_from: 'pack' as const, attribution: null, source: null }, concepts: [], prerequisites: [] };
const intro: ProsePageRead = { ...packPage, id: 'intro', title: unit.pages[0].title, blocks: [{ text: 'Look for undefended pieces.', fen: null, caption: null }] };
const example: LessonRead = { ...packPage, id: 'example', title: unit.pages[1].title, objective: 'Try a move.', fen, themes: [] };

function view(search: string, onNavigate = vi.fn(), onOpenPuzzleLibrary = vi.fn()) {
  return <FoundationsScreen search={search} onNavigate={onNavigate} onOpenPuzzleLibrary={onOpenPuzzleLibrary} />;
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(FoundationsApi, 'open').mockResolvedValue(path);
  vi.spyOn(FoundationsApi, 'path').mockResolvedValue(path);
  vi.spyOn(FoundationsApi, 'openUnit').mockResolvedValue({ unit_id: unit.id, first_opened_at: '2026-01-02T12:00:00Z', last_opened_at: '2026-01-02T12:00:00Z' });
});

describe('Foundations screens', () => {
  it('orders the units, links the prerequisite and recurring evidence, and starts a unit without a prerequisite pass', async () => {
    const start = vi.spyOn(FoundationsApi, 'start').mockResolvedValue(open);
    const navigate = vi.fn();
    const { rerender } = render(view('', navigate));
    const list = await screen.findByRole('list', { name: 'Units' });
    // The screen opens the path once; only a path still being checked is read again.
    expect(FoundationsApi.open).toHaveBeenCalledOnce();
    expect(FoundationsApi.path).not.toHaveBeenCalled();
    expect(within(list).getAllByRole('link').map(item => item.textContent)).toEqual([first.title, unit.title]);
    expect(within(list).getByText(/Suggested for your games/)).toBeVisible();
    rerender(view('?unit=hanging', navigate));
    expect(screen.getByText(/Recurring in your games: missed capture, 4 games/)).toBeVisible();
    expect(screen.getByRole('link', { name: 'See your recurring patterns' })).toHaveAttribute('href', '/profile#recurring-pattern');
    expect(screen.getByRole('link', { name: first.title })).toHaveAttribute('href', '/foundations?unit=attack');
    fireEvent.click(screen.getByRole('button', { name: 'Start checkpoint' }));
    expect(start).toHaveBeenCalledWith(unit.id);
    await vi.waitFor(() => expect(navigate).toHaveBeenCalledWith('/foundations?attempt=attempt'));
  });

  it('records a unit the player opens, not the list of units, and says so when that fails', async () => {
    const { rerender } = render(view(''));
    await screen.findByRole('list', { name: 'Units' });
    expect(FoundationsApi.openUnit).not.toHaveBeenCalled();
    rerender(view('?unit=unknown'));
    expect(FoundationsApi.openUnit).not.toHaveBeenCalled();
    rerender(view('?unit=hanging'));
    rerender(view('?unit=hanging&page=example'));
    expect(FoundationsApi.openUnit).toHaveBeenCalledExactlyOnceWith('hanging');
    vi.mocked(FoundationsApi.openUnit).mockRejectedValueOnce(new ApiRequestError('failed', 500));
    rerender(view('?unit=attack'));
    expect(await screen.findByText(/Couldn't save that you opened this unit/)).toBeVisible();
    // The unit stays readable, and trying again saves the opening.
    expect(screen.getByRole('heading', { level: 1, name: first.title })).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await vi.waitFor(() => expect(FoundationsApi.openUnit).toHaveBeenCalledTimes(3));
    await vi.waitFor(() => expect(screen.queryByText(/Couldn't save/)).not.toBeInTheDocument());
  });

  it.each(['', '?unit=hanging'])('leaves a failed save behind on going to "%s", and saves again on coming back', async next => {
    vi.mocked(FoundationsApi.openUnit).mockRejectedValueOnce(new ApiRequestError('failed', 500));
    const { rerender } = render(view('?unit=attack'));
    expect(await screen.findByText(/Couldn't save that you opened this unit/)).toBeVisible();
    rerender(view(next));
    expect(screen.queryByText(/Couldn't save/)).not.toBeInTheDocument();
    rerender(view('?unit=attack'));
    await vi.waitFor(() => expect(FoundationsApi.openUnit).toHaveBeenLastCalledWith('attack'));
    expect(FoundationsApi.openUnit).toHaveBeenCalledTimes(next === '' ? 2 : 3);
    expect(screen.queryByText(/Couldn't save/)).not.toBeInTheDocument();
  });

  it('moves focus to the path heading when going back from a unit', async () => {
    const { rerender } = render(view('?unit=hanging'));
    // The heading appears before the effect that focuses it has to run.
    await vi.waitFor(() => expect(screen.getByRole('heading', { level: 1, name: unit.title })).toHaveFocus());
    rerender(view(''));
    await vi.waitFor(() => expect(screen.getByRole('heading', { level: 1, name: path.title })).toHaveFocus());
  });

  it('uses the built-in pack pages and navigates in both directions without community warnings', async () => {
    vi.spyOn(LessonPacksApi, 'page').mockResolvedValue(intro);
    vi.spyOn(LessonPacksApi, 'lesson').mockResolvedValue(example);
    const navigate = vi.fn();
    const { rerender } = render(view('?unit=hanging&page=intro', navigate));
    expect(await screen.findByText('Spot64 foundations path')).toBeVisible();
    expect(screen.queryByText(/Community pack/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Next: Take the rook' }));
    expect(navigate).toHaveBeenLastCalledWith('/foundations?unit=hanging&page=example');
    rerender(view('?unit=hanging&page=example', navigate));
    expect(await screen.findByRole('button', { name: 'Show hint' })).toBeEnabled();
    fireEvent.click(screen.getByRole('button', { name: 'Previous: Spot the loose piece' }));
    expect(navigate).toHaveBeenLastCalledWith('/foundations?unit=hanging&page=intro');
  });

  it('does not request a prose page before the installed path is checked', async () => {
    vi.mocked(FoundationsApi.open).mockResolvedValue({ ...path, state: 'verifying', units: [{ ...unit, state: 'checking' }] });
    const page = vi.spyOn(LessonPacksApi, 'page');
    render(view('?unit=hanging&page=intro'));
    expect(await screen.findByText('Checking the path before this page can open…')).toBeVisible();
    expect(page).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Back to the unit' })).toBeEnabled();
  });

  it('shows how much of the path is checked, only while it is being checked', async () => {
    vi.mocked(FoundationsApi.open).mockResolvedValue({ ...path, state: 'verifying', pages_checked: 12, pages_total: 128 });
    const rendered = render(view(''));
    const bar = await screen.findByRole('progressbar', { name: 'Checking positions' });
    expect(bar).toHaveAttribute('aria-valuetext', '12 of 128');
    // The count changes all the time, so it stays out of the announced status.
    expect(screen.getByRole('status')).toHaveTextContent(/^Checking positions…$/);
    rendered.unmount();
    vi.mocked(FoundationsApi.open).mockResolvedValue(path);
    render(view(''));
    expect(await screen.findByText('Positions checked')).toBeVisible();
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
  });

  it('keeps the pages open and points to practice when every checkpoint position has been seen', async () => {
    vi.mocked(FoundationsApi.open).mockResolvedValue({ ...path, units: [{ ...unit, state: 'used_up', reason: 'Every position was shown.' }] });
    render(view('?unit=hanging'));
    expect(await screen.findByText('You have seen every checkpoint position. Practise with the links below.')).toBeVisible();
    expect(screen.getByRole('link', { name: 'Take the rook' })).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Start checkpoint' })).not.toBeInTheDocument();
  });

  it('shows a resume link instead of starting an attempt again', async () => {
    vi.mocked(FoundationsApi.open).mockResolvedValue({ ...path, units: [{ ...unit, state: 'in_progress', open_attempt: open.id }] });
    render(view('?unit=hanging'));
    expect(await screen.findByRole('link', { name: 'Resume checkpoint' })).toHaveAttribute('href', '/foundations?attempt=attempt');
    expect(screen.queryByRole('button', { name: 'Start checkpoint' })).not.toBeInTheDocument();
  });

  it('keeps the board and engine feedback visible until the player moves on, then resumes at the next position', async () => {
    const result: CheckpointPositionRead = { ...position, move: { move: 'd2d4', san: 'd4' }, correct: false, verdict: 'not_accepted',
      explanation: 'Develop with tempo.', accepted: [{ move: 'e2e4', san: 'e4' }] };
    const following: CheckpointAttemptRead = { ...open, current: { ...position, position: 1, objective: 'Find the capture.' }, answered: [result] };
    const get = vi.spyOn(FoundationsApi, 'attempt').mockResolvedValueOnce(open).mockResolvedValue(following);
    const answer = vi.spyOn(FoundationsApi, 'answer').mockResolvedValue({ attempt: following, result, feedback: 'Your opponent gets the centre.', reply: { move: 'd7d5', san: 'd5' } });
    const rendered = render(view('?attempt=attempt'));
    expect(await screen.findByRole('heading', { name: 'Position 1 of 2' })).toBeVisible();
    expect(screen.queryByRole('button', { name: /hint/i })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Type a move' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Move to play' }), { target: { value: 'd2d4' } });
    fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
    expect(await screen.findByText('Your opponent gets the centre.')).toBeVisible();
    expect(answer).toHaveBeenCalledExactlyOnceWith('attempt', { position: 0, move: 'd2d4' });
    expect(screen.getByText('Accepted answer: e4.')).toBeVisible();
    expect(screen.getByRole('list', { name: 'Board annotations' })).toHaveTextContent('Better move: e4.');
    expect(screen.getByText('White to move.')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Show your move' }));
    expect(screen.queryByRole('list', { name: 'Board annotations' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show your move' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('Your move: d4. Reply: d5.')).toBeVisible();
    expect(screen.queryByText('Find the capture.')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Next position' }));
    expect(screen.getByRole('heading', { name: 'Position 2 of 2' })).toBeVisible();
    rendered.unmount();
    render(view('?attempt=attempt'));
    expect(await screen.findByText('Find the capture.')).toBeVisible();
    expect(get).toHaveBeenCalledTimes(2);
  });

  it('gives a failed attempt’s result, retry date and real practice destinations', async () => {
    const date = '2026-01-03T12:00:00Z';
    vi.spyOn(FoundationsApi, 'attempt').mockResolvedValue({ ...open, state: 'failed', correct: 1, current: null, retry_from: date, practice });
    const openSettings = vi.fn();
    render(view('?attempt=attempt', vi.fn(), openSettings));
    expect(await screen.findByRole('heading', { name: 'Not passed yet' })).toBeVisible();
    expect(screen.getByText('1 of 2 correct.')).toBeVisible();
    expect(screen.getByText(/Try again from/).querySelector('time')).toHaveAttribute('datetime', date);
    expect(screen.getByRole('link', { name: /Read the introduction/ })).toHaveAttribute('href', '/foundations?unit=hanging&page=intro');
    expect(screen.getByRole('link', { name: 'Theme puzzles: Fork' })).toHaveAttribute('href', '/puzzles?theme=fork');
    expect(screen.getByRole('link', { name: 'Your mistakes' })).toHaveAttribute('href', '/puzzles?mode=mistakes');
    expect(screen.queryByRole('link', { name: 'Theme puzzles: Mate' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Open puzzle library settings' }));
    expect(openSettings).toHaveBeenCalledOnce();
  });

  it('shows the saved answer when the reply to a move fails, without sending the move again', async () => {
    const saved: CheckpointPositionRead = { ...position, move: { move: 'd2d4', san: 'd4' }, correct: false, verdict: 'not_accepted',
      accepted: [{ move: 'e2e4', san: 'e4' }] };
    const following = { ...open, answered: [saved], current: { ...position, position: 1, title: 'Second move', objective: 'Find the capture.' } };
    const get = vi.spyOn(FoundationsApi, 'attempt').mockResolvedValueOnce(open).mockResolvedValue(following);
    const answer = vi.spyOn(FoundationsApi, 'answer').mockRejectedValue(new ApiRequestError('Engine unavailable', 503));
    render(view('?attempt=attempt'));
    fireEvent.click(await screen.findByRole('button', { name: 'Type a move' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Move to play' }), { target: { value: 'd2d4' } });
    fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
    expect(await screen.findByText('Not this time. The answer is below.')).toBeVisible();
    expect(screen.getByText('Accepted answer: e4.')).toBeVisible();
    expect(answer).toHaveBeenCalledExactlyOnceWith('attempt', { position: 0, move: 'd2d4' });
    expect(get).toHaveBeenCalledTimes(2);
    fireEvent.click(screen.getByRole('button', { name: 'Next position' }));
    expect(screen.getByText('Find the capture.')).toBeVisible();
  });

  it('explains when a path update interrupts a move, with no result or retry date', async () => {
    vi.spyOn(FoundationsApi, 'attempt').mockResolvedValueOnce(open).mockResolvedValue({ ...open, state: 'interrupted', current: null });
    vi.spyOn(FoundationsApi, 'answer').mockRejectedValue(new ApiRequestError('Old attempt', 409));
    render(view('?attempt=attempt'));
    fireEvent.click(await screen.findByRole('button', { name: 'Type a move' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Move to play' }), { target: { value: 'e2e4' } });
    fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
    expect(await screen.findByRole('heading', { name: 'The path was updated' })).toBeVisible();
    expect(screen.queryByText(/of 2 correct/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Try again from/)).not.toBeInTheDocument();
  });
});
