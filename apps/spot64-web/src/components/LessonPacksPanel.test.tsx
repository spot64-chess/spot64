import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { LessonPacksApi } from '../api/lessonPacks';
import type { LessonRead, PackRead } from '../api/types';
import { LessonPacksPanel } from './LessonPacksPanel';
import { PackLessonPlayer } from './PackLessonPlayer';

vi.mock('chessground', () => ({ Chessground: () => ({ set: vi.fn(), destroy: vi.fn(), redrawAll: vi.fn() }) }));
vi.mock('../api/lessonPacks', () => ({ MAX_PACK_BYTES: 512 * 1024, LessonPacksApi: {
  list: vi.fn(), install: vi.fn(), retry: vi.fn(), uninstall: vi.fn(), file: vi.fn(), lesson: vi.fn(), check: vi.fn(),
} }));
const lesson: LessonRead = { id: 'mate', title: 'Finish', pack_id: 'sample', pack_title: 'Sample pack', author: '<b>Author</b>', chapter_title: null, fen: '7k/5Q2/6K1/8/8/8/8/8 w - - 0 1', objective: 'Find mate', themes: ['mate'], concepts: [], prerequisites: [], licence: { licence: 'CC0-1.0', licence_from: 'pack', attribution: null, source: null } };
const pack: PackRead = { id: 'sample', title: 'Sample pack', author: '<b>Author</b>', licence: 'CC0-1.0', version: '1.0', description: null, source: null, sha256: 'a'.repeat(64), format_version: 1, file_kept: true, attribution: null, installed_at: '2026-11-24T12:00:00Z', state: 'verified', reason: null, chapters: [{ id: null, title: null, pages: [
  { kind: 'lesson', id: 'mate', title: 'Finish', state: 'verified', failing_ply: null, reason: null, failing_answer: null },
  { kind: 'lesson', id: 'bad', title: 'Unsound', state: 'rejected', failing_ply: 1, reason: 'Move is not sound', failing_answer: null },
] }] };
const unplayed = { answer: null, comment: null, also_accepted: [] };
beforeEach(() => { vi.resetAllMocks(); vi.mocked(LessonPacksApi.list).mockResolvedValue([pack]); vi.mocked(LessonPacksApi.lesson).mockResolvedValue(lesson); });
afterEach(() => vi.useRealTimers());

describe('community lesson packs', () => {
  it('shows provenance and rejection reasons as text and opens only verified lessons in place of the list', async () => {
    render(<LessonPacksPanel />);
    const opener = await screen.findByRole('button', { name: 'Open Finish' });
    expect(screen.getByText(/Unsound: Not usable, problem at solution move 1\. Move is not sound/)).toBeInTheDocument();
    expect(screen.getByText('Ready')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Open Unsound' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Retry/ })).not.toBeInTheDocument();
    expect(screen.getByText(/By <b>Author<\/b> · Licence: CC0-1.0 · Version 1.0/)).toBeInTheDocument();
    fireEvent.click(opener);
    await screen.findByText(/Find mate/);
    expect(LessonPacksApi.lesson).toHaveBeenCalledWith('sample', 'mate');
    expect(screen.queryByRole('heading', { name: 'Community lesson packs' })).not.toBeInTheDocument();
  });
  it('focuses the opened lesson heading and returns focus to its opening button on Back', async () => {
    render(<LessonPacksPanel />);
    fireEvent.click(await screen.findByRole('button', { name: 'Open Finish' }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Finish' })).toHaveFocus());
    fireEvent.click(screen.getByRole('button', { name: 'Back to lesson packs' }));
    expect(screen.getByRole('button', { name: 'Open Finish' })).toHaveFocus();
    expect(screen.queryByRole('heading', { name: 'Finish' })).not.toBeInTheDocument();
  });
  it('keeps an open uninstall confirmation while a lesson is open and shows it again on Back', async () => {
    render(<LessonPacksPanel />);
    const opener = await screen.findByRole('button', { name: 'Open Finish' });
    fireEvent.click(screen.getByRole('button', { name: 'Uninstall Sample pack' }));
    expect(screen.getByRole('button', { name: 'Cancel uninstall' })).toHaveFocus();
    fireEvent.click(opener);
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Finish' })).toHaveFocus());
    fireEvent.click(screen.getByRole('button', { name: 'Back to lesson packs' }));
    expect(screen.getByRole('group', { name: 'Confirm uninstall Sample pack' })).toBeInTheDocument();
    expect(LessonPacksApi.uninstall).not.toHaveBeenCalled();
  });
  it('rejects oversized files before uploading and sends the original accepted file', async () => {
    render(<LessonPacksPanel />);
    const input = screen.getByLabelText('Add a lesson pack file');
    fireEvent.change(input, { target: { files: [new File([new Uint8Array(512 * 1024 + 1)], 'large.json')] } });
    expect(await screen.findByRole('alert')).toHaveTextContent('at most 512 KB');
    expect(LessonPacksApi.install).not.toHaveBeenCalled();
    const file = new File(['{"format":"spot64-lesson-pack"}'], 'pack.json');
    vi.mocked(LessonPacksApi.install).mockResolvedValue(pack);
    fireEvent.change(input, { target: { files: [file] } });
    await waitFor(() => expect(LessonPacksApi.install).toHaveBeenCalledWith(file));
  });
  it('focuses safe uninstall controls and the panel after uninstall', async () => {
    render(<LessonPacksPanel />);
    fireEvent.click(await screen.findByRole('button', { name: 'Uninstall Sample pack' }));
    expect(LessonPacksApi.uninstall).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Cancel uninstall' })).toHaveFocus();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel uninstall' }));
    expect(screen.getByRole('button', { name: 'Uninstall Sample pack' })).toHaveFocus();
    fireEvent.click(screen.getByRole('button', { name: 'Uninstall Sample pack' }));
    expect(screen.getByRole('button', { name: 'Cancel uninstall' })).toHaveFocus();
    vi.mocked(LessonPacksApi.list).mockResolvedValue([]);
    fireEvent.click(screen.getByRole('button', { name: 'Confirm uninstall Sample pack' }));
    await waitFor(() => expect(LessonPacksApi.uninstall).toHaveBeenCalledWith('sample'));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Open Finish' })).not.toBeInTheDocument());
    expect(screen.getByRole('heading', { name: 'Community lesson packs' })).toHaveFocus();
    expect(screen.getByText('You have no lesson packs yet.')).toBeInTheDocument();
  });
  it('polls pending verification and offers retry for unavailable verification', async () => {
    vi.useFakeTimers();
    vi.mocked(LessonPacksApi.list).mockResolvedValueOnce([{ ...pack, state: 'pending' }]).mockResolvedValue([{ ...pack, state: 'unavailable', reason: 'No engine' }]);
    render(<LessonPacksPanel />);
    await act(async () => { await Promise.resolve(); });
    expect(screen.queryByRole('button', { name: 'Open Finish' })).not.toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(1500); });
    expect(screen.getByText('Could not be checked: No engine')).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'Sample pack lessons' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Retry Sample pack' }));
    await act(async () => { await Promise.resolve(); });
    expect(LessonPacksApi.retry).toHaveBeenCalledWith('sample');
  });
  it('saves the kept pack file under the pack id, exactly as the server returns it', async () => {
    const file = new Blob(['{"format": "spot64-lesson-pack"}'], { type: 'application/json' });
    vi.mocked(LessonPacksApi.file).mockResolvedValue(file);
    const createObjectURL = vi.fn(() => 'blob:pack');
    const revokeObjectURL = vi.fn();
    vi.stubGlobal('URL', { createObjectURL, revokeObjectURL });
    const saved: { name: string; href: string }[] = [];
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      saved.push({ name: this.download, href: this.href });
    });
    try {
      render(<LessonPacksPanel />);
      fireEvent.click(await screen.findByRole('button', { name: 'Save pack file: Sample pack' }));
      await waitFor(() => expect(saved).toEqual([{ name: 'sample.json', href: 'blob:pack' }]));
      expect(LessonPacksApi.file).toHaveBeenCalledWith('sample');
      expect(createObjectURL).toHaveBeenCalledWith(file);
      expect(revokeObjectURL).toHaveBeenCalledWith('blob:pack');
      expect(LessonPacksApi.list).toHaveBeenCalledTimes(1);
    } finally {
      click.mockRestore();
      vi.unstubAllGlobals();
    }
  });
  it('says a pack added before files were kept cannot be saved, instead of offering to save it', async () => {
    vi.mocked(LessonPacksApi.list).mockResolvedValue([{ ...pack, file_kept: false }]);
    render(<LessonPacksPanel />);
    expect(await screen.findByText(/Spot64 did not keep a copy of this file when it was added\. To be able to save it, uninstall the pack and add it again from your file\./)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Save pack file/ })).not.toBeInTheDocument();
  });
});

describe('community lesson player', () => {
  it('requests hints without moving and checks keyboard moves on the server before completion', async () => {
    vi.mocked(LessonPacksApi.check).mockResolvedValueOnce({ accepted: false, fen: lesson.fen, ply: 0, reply: null, complete: false, hints: ['Protect the queen'], explanation: null, ...unplayed })
      .mockResolvedValueOnce({ accepted: false, fen: lesson.fen, ply: 0, reply: null, complete: false, hints: [], explanation: null, ...unplayed })
      .mockResolvedValueOnce({ accepted: true, fen: '7k/6Q1/6K1/8/8/8/8/8 b - - 1 1', ply: 1, reply: null, complete: true, hints: [], explanation: 'Mate explanation', ...unplayed });
    render(<PackLessonPlayer lesson={lesson} onClose={vi.fn()} />);
    expect(screen.queryByText('Mate explanation')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Show hint' }));
    await screen.findByText('Protect the queen');
    expect(LessonPacksApi.check).toHaveBeenLastCalledWith('sample', 'mate', { played: [], hint: true });
    function move(value: string) {
      fireEvent.change(screen.getByRole('textbox', { name: /move/i }), { target: { value } });
      fireEvent.submit(screen.getByRole('form', { name: 'Enter chess move' }));
    }
    move('f7e6');
    await screen.findByText('That is not the lesson’s move. Try again.');
    expect(screen.getByRole('list', { name: 'Lesson hints' })).toHaveTextContent('Protect the queen');
    move('f7g7');
    await screen.findByText('Mate explanation');
    expect(screen.getByRole('list', { name: 'Lesson hints' })).toHaveTextContent('Protect the queen');
    expect(LessonPacksApi.check).toHaveBeenLastCalledWith('sample', 'mate', { played: [], move: 'f7g7' });
    expect(screen.getByRole('button', { name: 'Show hint' })).toBeDisabled();
  });
  it('sends every move and reply played so far, and nothing for a refused move', async () => {
    const start = { ...lesson, fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1' };
    vi.mocked(LessonPacksApi.check)
      .mockResolvedValueOnce({ accepted: true, fen: 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2', ply: 2, reply: 'e7e5', complete: false, hints: [], explanation: null, ...unplayed })
      .mockResolvedValueOnce({ accepted: false, fen: 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2', ply: 2, reply: null, complete: false, hints: [], explanation: null, ...unplayed })
      .mockResolvedValueOnce({ accepted: true, fen: 'rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2', ply: 3, reply: null, complete: true, hints: [], explanation: 'Developed', ...unplayed });
    render(<PackLessonPlayer lesson={start} onClose={vi.fn()} />);
    function move(value: string) {
      fireEvent.change(screen.getByRole('textbox', { name: /move/i }), { target: { value } });
      fireEvent.submit(screen.getByRole('form', { name: 'Enter chess move' }));
    }
    move('e2e4');
    await screen.findByText('Correct. Keep going.');
    move('a2a3');
    await screen.findByText('That is not the lesson’s move. Try again.');
    move('g1f3');
    await screen.findByText('Developed');
    expect(vi.mocked(LessonPacksApi.check).mock.calls.map(call => call[2])).toEqual([
      { played: [], move: 'e2e4' },
      { played: ['e2e4', 'e7e5'], move: 'a2a3' },
      { played: ['e2e4', 'e7e5'], move: 'g1f3' },
    ]);
  });
});
