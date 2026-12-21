import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { LessonPacksApi } from '../api/lessonPacks';
import type { LessonRead, PackRead, ProsePageRead } from '../api/types';
import { LessonPacksPanel } from './LessonPacksPanel';
import { PackLessonPlayer } from './PackLessonPlayer';

vi.mock('chessground', () => ({ Chessground: () => ({ set: vi.fn(), destroy: vi.fn(), redrawAll: vi.fn() }) }));
vi.mock('../api/lessonPacks', () => ({ MAX_PACK_BYTES: 512 * 1024, LessonPacksApi: {
  list: vi.fn(), install: vi.fn(), retry: vi.fn(), uninstall: vi.fn(), file: vi.fn(), lesson: vi.fn(), page: vi.fn(), check: vi.fn(),
} }));
const lesson: LessonRead = { id: 'mate', title: 'Finish', pack_id: 'sample', pack_title: 'Sample pack', author: '<b>Author</b>', builtin: false, chapter_title: null, fen: '7k/5Q2/6K1/8/8/8/8/8 w - - 0 1', objective: 'Find mate', themes: ['mate'], concepts: [], prerequisites: [], licence: { licence: 'CC0-1.0', licence_from: 'pack', attribution: null, source: null } };
const pack: PackRead = { id: 'sample', title: 'Sample pack', author: '<b>Author</b>', licence: 'CC0-1.0', version: '1.0', description: null, source: null, sha256: 'a'.repeat(64), format_version: 1, file_kept: true, builtin: false, attribution: null, installed_at: '2026-11-24T12:00:00Z', state: 'verified', reason: null, chapters: [{ id: null, title: null, checkpoint: null, pages: [
  { kind: 'lesson', id: 'mate', title: 'Finish', state: 'verified', failing_ply: null, reason: null, failing_answer: null },
  { kind: 'lesson', id: 'bad', title: 'Unsound', state: 'rejected', failing_ply: 1, reason: 'Move is not sound', failing_answer: null },
] }] };
const unplayed = { answer: null, comment: null, also_accepted: [] };
const fromPack = { licence: 'CC0-1.0', licence_from: 'pack' as const, attribution: 'A. Author', source: null };
const course: PackRead = { ...pack, id: 'course', title: 'Mates course', format_version: 2, attribution: 'A. Author', chapters: [
  { id: 'queen', title: 'Mate with the queen', checkpoint: null, pages: [
    { kind: 'prose', id: 'intro', title: 'What mate is', state: null, failing_ply: null, reason: null, failing_answer: null },
    { kind: 'lesson', id: 'two-mates', title: 'Two mates', state: 'verified', failing_ply: null, reason: null, failing_answer: null },
    { kind: 'lesson', id: 'stalemate', title: 'Stalemate trap', state: 'rejected', failing_ply: 1, reason: 'The engine does not confirm this move as a good move', failing_answer: 'qe6' },
  ] },
] };
const intro: ProsePageRead = { id: 'intro', title: 'What mate is', pack_id: 'course', pack_title: 'Mates course', author: 'A. Author', builtin: false, chapter_title: 'Mate with the queen',
  blocks: [
    { text: 'Mate ends the game.\nThe king cannot escape.', fen: null, caption: null },
    { text: null, fen: '7k/6Q1/6K1/8/8/8/8/8 b - - 1 1', caption: 'Mate.' },
    { text: null, fen: 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1', caption: null },
  ],
  concepts: [{ id: 'checkmate', name: 'Checkmate', status: 'active', replaced_by: [], prefer: [] }],
  prerequisites: [{ id: 'check', name: 'Check', status: 'active', replaced_by: [], prefer: [], taught_in: [] }], licence: fromPack };
const twoMates: LessonRead = { ...lesson, id: 'two-mates', title: 'Two mates', pack_id: 'course', pack_title: 'Mates course', chapter_title: 'Mate with the queen', themes: [],
  concepts: [{ id: 'old_idea', name: 'Old idea', status: 'retired', replaced_by: [{ id: 'fork', name: 'Fork' }], prefer: [] }],
  prerequisites: [{ id: 'checkmate', name: 'Checkmate', status: 'active', replaced_by: [], prefer: [], taught_in: [{ id: 'intro', title: 'What mate is' }] }],
  licence: { licence: 'CC-BY-4.0', licence_from: 'chapter', attribution: 'Chapter author', source: 'A real game' } };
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

describe('community courses', () => {
  beforeEach(() => {
    vi.mocked(LessonPacksApi.list).mockResolvedValue([course]);
    vi.mocked(LessonPacksApi.page).mockResolvedValue(intro);
    vi.mocked(LessonPacksApi.lesson).mockResolvedValue(twoMates);
  });
  it('lists chapters and pages in order, names the failing answer and opens only prose and verified lessons', async () => {
    render(<LessonPacksPanel />);
    const pages = await screen.findByRole('list', { name: 'Mate with the queen: pages' });
    expect(screen.getByRole('heading', { name: 'Mate with the queen' })).toBeInTheDocument();
    expect([...pages.querySelectorAll(':scope > li > span')].map(item => item.textContent)).toEqual([
      'What mate is: Text page',
      'Two mates: Ready',
      'Stalemate trap: Not usable, problem in the answer qe6 at move 1. The engine does not confirm this move as a good move',
    ]);
    expect(screen.getByRole('button', { name: 'Read What mate is' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Open Two mates' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Open Stalemate trap' })).not.toBeInTheDocument();
    expect(screen.getByText('Credit: A. Author')).toBeInTheDocument();
  });
  it('numbers a failing answer by the player’s move, counting the opponent’s reply with the move it answers', async () => {
    const [prose, two, stalemate] = course.chapters[0].pages;
    vi.mocked(LessonPacksApi.list).mockResolvedValue([{ ...course, chapters: [{ ...course.chapters[0], pages: [prose, two,
      { ...stalemate, failing_ply: 3, failing_answer: 'rh8' }, { ...stalemate, id: 'reply', title: 'Bad reply', failing_ply: 4, failing_answer: 'kg2', reason: 'The opponent’s reply is illegal' }] }] }]);
    render(<LessonPacksPanel />);
    expect(await screen.findByText(/Stalemate trap: Not usable, problem in the answer rh8 at move 2\./)).toBeInTheDocument();
    expect(screen.getByText(/Bad reply: Not usable, problem in the answer kg2 at move 2\./)).toBeInTheDocument();
  });
  it('counts a unit’s checkpoint positions and names the unusable ones without showing them', async () => {
    vi.mocked(LessonPacksApi.list).mockResolvedValue([{ ...course, format_version: 3, chapters: [{ ...course.chapters[0], checkpoint: {
      positions: 15, confirmed: 14, rejected: [{ id: 'queen-c03', number: 3, reason: 'The engine also rates Qh5 as good; a checkpoint must accept every good move' }],
    } }] }]);
    render(<LessonPacksPanel />);
    expect(await screen.findByText('Checkpoint positions: 14 of 15 confirmed. They stay hidden until a checkpoint shows them.')).toBeInTheDocument();
    const unusable = screen.getByRole('list', { name: 'Mate with the queen: checkpoint positions not usable' });
    expect(unusable).toHaveTextContent('Position 3: Not usable. The engine also rates Qh5 as good; a checkpoint must accept every good move');
    expect(screen.queryByRole('button', { name: /queen-c03/ })).not.toBeInTheDocument();
  });
  it('says a unit’s checkpoint positions are not checked yet while any is still pending, and lists the unusable ones found so far', async () => {
    vi.mocked(LessonPacksApi.list).mockResolvedValue([{ ...course, format_version: 3, state: 'verifying', chapters: [{ ...course.chapters[0], checkpoint: {
      positions: 15, confirmed: 3, rejected: [{ id: 'queen-c03', number: 3, reason: 'The engine also rates Qh5 as good; a checkpoint must accept every good move' }],
    } }] }]);
    render(<LessonPacksPanel />);
    expect(await screen.findByText('Checkpoint positions: not checked yet. They stay hidden until a checkpoint shows them.')).toBeInTheDocument();
    expect(screen.queryByText(/3 of 15 confirmed/)).not.toBeInTheDocument();
    expect(screen.getByRole('list', { name: 'Mate with the queen: checkpoint positions not usable' })).toHaveTextContent('Position 3: Not usable.');
  });
  it('shows nothing to open while the course is being checked', async () => {
    vi.mocked(LessonPacksApi.list).mockResolvedValue([{ ...course, state: 'verifying' }]);
    render(<LessonPacksPanel />);
    await screen.findByRole('list', { name: 'Mate with the queen: pages' });
    expect(screen.queryByRole('button', { name: /^(Read|Open) / })).not.toBeInTheDocument();
  });
  it('reads a prose page with its diagram, concepts and licence, moves to the next page and returns focus', async () => {
    render(<LessonPacksPanel />);
    fireEvent.click(await screen.findByRole('button', { name: 'Read What mate is' }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'What mate is' })).toHaveFocus());
    expect(LessonPacksApi.page).toHaveBeenCalledWith('course', 'intro');
    expect(screen.getByText(/Mate ends the game\.\s+The king cannot escape\./)).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Diagram, Black to move. White: king g6; queen g7. Black: king h8.' })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Diagram, Black to move. White: king e1; queen d1; rooks a1, h1; bishops c1, f1; knights b1, g1; pawns a2, b2, c2, d2, e4, f2, g2, h2. Black: king e8; queen d8; rooks a8, h8; bishops c8, f8; knights b8, g8; pawns a7, b7, c7, d7, e7, f7, g7, h7.' })).toBeInTheDocument();
    expect(screen.getByText('Mate.')).toBeInTheDocument();
    expect(screen.getByText('Teaches: Checkmate')).toBeInTheDocument();
    expect(screen.getByText('Builds on: Check')).toBeInTheDocument();
    expect(screen.getByText(/Licence: CC0-1.0 \(from the pack\) · Credit: A\. Author\. This is the author’s declaration/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Previous/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Next: Two mates' }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Two mates' })).toHaveFocus());
    expect(LessonPacksApi.lesson).toHaveBeenCalledWith('course', 'two-mates');
    fireEvent.click(screen.getByRole('button', { name: 'Back to lesson packs' }));
    expect(screen.getByRole('button', { name: 'Open Two mates' })).toHaveFocus();
  });
  it('shows a retired concept by its own name with its replacement, and links a prerequisite to the page teaching it', async () => {
    render(<LessonPacksPanel />);
    fireEvent.click(await screen.findByRole('button', { name: 'Open Two mates' }));
    expect(await screen.findByText('Teaches: Old idea (retired; replaced by Fork)')).toBeInTheDocument();
    expect(screen.getByText('Builds on: Checkmate (taught in What mate is)')).toBeInTheDocument();
    expect(screen.getByText(/Licence: CC-BY-4.0 \(from the chapter\) · Credit: Chapter author · Source: A real game\./)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Go to What mate is' }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'What mate is' })).toHaveFocus());
  });
  it('offers no Go to for a page that cannot open', async () => {
    vi.mocked(LessonPacksApi.lesson).mockResolvedValue({ ...twoMates, prerequisites: [{ ...twoMates.prerequisites[0], taught_in: [{ id: 'intro', title: 'What mate is' }, { id: 'stalemate', title: 'Stalemate trap' }] }] });
    render(<LessonPacksPanel />);
    fireEvent.click(await screen.findByRole('button', { name: 'Open Two mates' }));
    expect(await screen.findByRole('button', { name: 'Go to What mate is' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Go to Stalemate trap' })).not.toBeInTheDocument();
  });
  it('steps Next over a page that cannot open to the next one that can', async () => {
    const [prose, two, stalemate] = course.chapters[0].pages;
    vi.mocked(LessonPacksApi.list).mockResolvedValue([{ ...course, chapters: [{ ...course.chapters[0], pages: [prose, stalemate, two] }] }]);
    render(<LessonPacksPanel />);
    fireEvent.click(await screen.findByRole('button', { name: 'Read What mate is' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Next: Two mates' }));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Two mates' })).toHaveFocus());
  });
  it('shows a failure to open the next page on the open page, and not again after Back', async () => {
    vi.mocked(LessonPacksApi.lesson).mockRejectedValue(new Error('network down'));
    render(<LessonPacksPanel />);
    fireEvent.click(await screen.findByRole('button', { name: 'Read What mate is' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Next: Two mates' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('network down');
    expect(screen.getByRole('heading', { name: 'What mate is' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Back to lesson packs' }));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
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
    await screen.findByText('That is not one of the lesson’s accepted moves. Try again.');
    expect(screen.getByRole('list', { name: 'Lesson hints' })).toHaveTextContent('Protect the queen');
    move('f7g7');
    await screen.findByText('Mate explanation');
    expect(screen.getByRole('list', { name: 'Lesson hints' })).toHaveTextContent('Protect the queen');
    expect(LessonPacksApi.check).toHaveBeenLastCalledWith('sample', 'mate', { played: [], move: 'f7g7' });
    expect(screen.getByRole('button', { name: 'Show hint' })).toBeDisabled();
  });
  it('shows the comment of the answer played and, at the end, the other accepted answers', async () => {
    vi.mocked(LessonPacksApi.check).mockResolvedValueOnce({ accepted: true, fen: '7k/5Q1Q/6K1/8/8/8/8/8 b - - 1 1', ply: 1, reply: null, complete: true, hints: [], explanation: 'Both mate.',
      answer: 'qf8', comment: 'The queen covers the back rank.', also_accepted: [{ ply: 1, move: 'f7g7', san: 'Qg7#', comment: 'The king protects the queen.' }] });
    render(<PackLessonPlayer lesson={lesson} onClose={vi.fn()} />);
    fireEvent.change(screen.getByRole('textbox', { name: /move/i }), { target: { value: 'f7f8' } });
    fireEvent.submit(screen.getByRole('form', { name: 'Enter chess move' }));
    expect(await screen.findByText('About your move: The queen covers the back rank.')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Also accepted' })).toHaveTextContent('Move 1: Qg7#. The king protects the queen.');
    expect(screen.getByText(/The opponent’s replies were only checked to be legal\./)).toBeInTheDocument();
  });
  it('keeps the comment on the last accepted move when the player asks for a hint', async () => {
    vi.mocked(LessonPacksApi.check)
      .mockResolvedValueOnce({ accepted: true, fen: '1k6/8/1K6/8/8/8/8/7R w - - 2 2', ply: 2, reply: 'a8b8', complete: false, hints: [], explanation: null, answer: 'kb6', comment: 'Your king takes b7.', also_accepted: [] })
      .mockResolvedValueOnce({ accepted: false, fen: '1k6/8/1K6/8/8/8/8/7R w - - 2 2', ply: 2, reply: null, complete: false, hints: ['Use the rook on the edge.'], explanation: null, answer: null, comment: null, also_accepted: [] });
    render(<PackLessonPlayer lesson={{ ...lesson, fen: 'k7/8/2K5/8/8/8/8/7R w - - 0 1' }} onClose={vi.fn()} />);
    fireEvent.change(screen.getByRole('textbox', { name: /move/i }), { target: { value: 'c6b6' } });
    fireEvent.submit(screen.getByRole('form', { name: 'Enter chess move' }));
    expect(await screen.findByText('About your move: Your king takes b7.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Show hint' }));
    expect(await screen.findByText('Use the rook on the edge.')).toBeInTheDocument();
    expect(screen.getByText('About your move: Your king takes b7.')).toBeInTheDocument();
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
    await screen.findByText('That is not one of the lesson’s accepted moves. Try again.');
    move('g1f3');
    await screen.findByText('Developed');
    expect(vi.mocked(LessonPacksApi.check).mock.calls.map(call => call[2])).toEqual([
      { played: [], move: 'e2e4' },
      { played: ['e2e4', 'e7e5'], move: 'a2a3' },
      { played: ['e2e4', 'e7e5'], move: 'g1f3' },
    ]);
  });
});
