import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { saveFile } from '../utils/saveFile';
import { RecordFiles } from './RecordFiles';

vi.mock('../utils/saveFile', () => ({ saveFile: vi.fn() }));

const archiveOf = (id: string) => new File([JSON.stringify({ format: 'spot64-player-archive', player: { id } })], 'archive.json');
const imported = { added: { schedule_review_observations: 3, review_schedules: 1 }, already_present: { review_schedules: 5 }, finished: { puzzle_runs: 1 }, brought_forward: { review_schedules: 2 } };
const sent = vi.fn<typeof fetch>();
const reply = (body: unknown, status = 200, headers = {}) => new Response(JSON.stringify(body), { status, headers });
const refuse = (detail: string, status: number) => sent.mockResolvedValueOnce(reply({ detail }, status));
const area = () => within(screen.getByRole('dialog'));

function openSave() { fireEvent.click(screen.getByRole('button', { name: 'Save a copy…' })); }

async function choose(label: string, file: File) {
  if (!screen.queryByRole('dialog')) fireEvent.click(screen.getByRole('button', { name: 'Restore a copy…' }));
  await act(async () => { fireEvent.change(screen.getByLabelText(label, { selector: 'input' }), { target: { files: [file] } }); });
}

beforeEach(() => {
  vi.setSystemTime(new Date(2026, 11, 5, 23, 30));
  localStorage.setItem('spot64_player_id', 'anna');
  localStorage.setItem('spot64_player_token:anna', 'anna-key');
  vi.stubGlobal('fetch', sent);
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); sent.mockReset(); vi.mocked(saveFile).mockReset(); localStorage.clear(); });

describe('saving', () => {
  it('saves both files as the server wrote them, under dated names', async () => {
    render(<RecordFiles />);
    openSave();
    sent.mockResolvedValueOnce(reply({ archive: 1 }));
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Save player archive' })); });
    sent.mockResolvedValueOnce(reply({ record: 1 }));
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Save training record' })); });
    const [[archiveName, archive], [recordName, record]] = vi.mocked(saveFile).mock.calls;
    expect([archiveName, recordName]).toEqual(['spot64-player-archive-2026-12-05.json', 'spot64-training-record-2026-12-05.json']);
    expect([await archive.text(), await record.text()]).toEqual(['{"archive":1}', '{"record":1}']);
    expect(sent.mock.calls.map(([url, init]) => [url, init?.method, new Headers(init?.headers).get('Authorization')])).toEqual([
      ['/v1/exports', 'POST', 'Bearer anna-key'], ['/v1/players/anna/training-record', undefined, 'Bearer anna-key'],
    ]);
    expect(area().getByText('Saved spot64-player-archive-2026-12-05.json to your downloads.')).toBeVisible();
    expect(area().getByText('Saved spot64-training-record-2026-12-05.json to your downloads.')).toBeVisible();
  });

  it('shows the notice of an archive too large to restore, after saving it', async () => {
    render(<RecordFiles />);
    openSave();
    sent.mockResolvedValueOnce(reply({}, 200, { 'Spot64-Archive-Notice': 'This archive is 300 MiB; import accepts at most 256 MiB.' }));
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Save player archive' })); });
    expect(saveFile).toHaveBeenCalledOnce();
    expect(area().getByRole('status')).toHaveTextContent('This archive is 300 MiB');
  });

  it('says when a file could not be saved and lets the player try again', async () => {
    render(<RecordFiles />);
    openSave();
    refuse('Player bearer token does not match', 403);
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Save training record' })); });
    expect(area().getByRole('alert')).toHaveTextContent('Couldn\'t save the training record.');
    expect(saveFile).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Save training record' })).toBeEnabled();
  });
});

describe('restoring a player archive', () => {
  it('sends the file with the key of its player and opens that player', async () => {
    localStorage.removeItem('spot64_player_id');
    const reload = vi.fn();
    render(<RecordFiles reload={reload} />);
    // Without a player there is nothing to save and no training to add to.
    expect(screen.queryByRole('button', { name: 'Save player archive' })).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Training record' })).not.toBeInTheDocument();
    sent.mockResolvedValueOnce(reply({ status: 'ok' }));
    const file = archiveOf('anna');
    await choose('Restore a player archive…', file);
    const [url, init] = sent.mock.calls[0];
    expect([url, init?.method, init?.body]).toEqual(['/v1/imports', 'POST', file]);
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer anna-key');
    expect(localStorage.getItem('spot64_player_id')).toBe('anna');
    expect(screen.getByText('Player archive restored.')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Continue and reload' }));
    expect(reload).toHaveBeenCalledOnce();
  });

  it('opens the restored player when its dialog is closed too', async () => {
    localStorage.removeItem('spot64_player_id');
    const reload = vi.fn();
    render(<RecordFiles reload={reload} />);
    sent.mockResolvedValueOnce(reply({ status: 'ok' }));
    await choose('Restore a player archive…', archiveOf('anna'));
    fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
    expect(reload).toHaveBeenCalledOnce();
  });

  it('asks before leaving the current player for another one', async () => {
    localStorage.setItem('spot64_player_token:ben', 'ben-key');
    render(<RecordFiles />);
    await choose('Restore a player archive…', archiveOf('ben'));
    expect(sent).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('button', { name: 'Restore and switch player' })).not.toBeInTheDocument();
    expect(localStorage.getItem('spot64_player_id')).toBe('anna');
    await choose('Restore a player archive…', archiveOf('ben'));
    sent.mockResolvedValueOnce(reply({ status: 'ok' }));
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Restore and switch player' })); });
    expect(new Headers(sent.mock.calls[0][1]?.headers).get('Authorization')).toBe('Bearer ben-key');
    expect(localStorage.getItem('spot64_player_id')).toBe('ben');
  });

  it('switches back to a player who is still in Spot64', async () => {
    localStorage.setItem('spot64_player_token:ben', 'ben-key');
    render(<RecordFiles />);
    await choose('Restore a player archive…', archiveOf('ben'));
    refuse('Player already exists', 409);
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Restore and switch player' })); });
    expect(area().getByRole('status')).toHaveTextContent('already in Spot64, so the archive changed nothing');
    expect(localStorage.getItem('spot64_player_id')).toBe('ben');
  });

  it('keeps the current player when the other one cannot be restored', async () => {
    localStorage.setItem('spot64_player_token:ben', 'old-key');
    render(<RecordFiles />);
    await choose('Restore a player archive…', archiveOf('ben'));
    refuse('Player bearer token does not match', 403);
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Restore and switch player' })); });
    expect(area().getByRole('alert')).toHaveTextContent('Restore it in the app or browser that saved it.');
    expect(localStorage.getItem('spot64_player_id')).toBe('anna');
  });

  it.each([
    [400, 'Invalid archive: made by a newer version of Spot64 (archive format 9)', 'update Spot64 and try again'],
    [403, 'Player bearer token does not match', 'Restore it in the app or browser that saved it.'],
    [409, 'Player already exists', 'This player is already in Spot64, so nothing was changed.'],
    [413, 'The archive is too large', 'larger than 256 MiB'],
  ])('explains a %i refusal in plain words and keeps the raw text under Details', async (status, detail, words) => {
    render(<RecordFiles />);
    refuse(detail, status);
    await choose('Restore a player archive…', archiveOf('anna'));
    const alert = area().getByRole('alert');
    expect(alert).toHaveTextContent(`Couldn't restore the player archive.`);
    expect(alert).toHaveTextContent(words);
    expect(alert).toHaveTextContent(detail);
    expect(localStorage.getItem('spot64_player_id')).toBe('anna');
  });

  it.each([
    ['a file that is not JSON', new File(['PK'], 'a.zip'), 'not a player archive'],
    ['a file without a player', new File(['{"format":"spot64-training-record"}'], 'a.json'), 'not a player archive'],
  ])('refuses %s without sending it', async (_, file, words) => {
    render(<RecordFiles />);
    await choose('Restore a player archive…', file);
    expect(area().getByRole('alert')).toHaveTextContent(words);
    expect(sent).not.toHaveBeenCalled();
  });

  it.each([
    ['no player', null],
    ['another player', 'anna'],
  ])('says at once when this app has no key for the archive, with %s open', async (_, open) => {
    if (open === null) localStorage.clear();
    render(<RecordFiles />);
    await choose('Restore a player archive…', archiveOf('ben'));
    expect(area().getByRole('alert')).toHaveTextContent('Restore it in the app or browser that saved it.');
    expect(screen.queryByRole('button', { name: 'Restore and switch player' })).not.toBeInTheDocument();
    expect(localStorage.getItem('spot64_player_id')).toBe(open);
    expect(sent).not.toHaveBeenCalled();
  });

  it('refuses a file over the limit before reading it', async () => {
    const file = archiveOf('anna');
    Object.defineProperty(file, 'size', { value: 256 * 1024 * 1024 + 1 });
    const read = vi.spyOn(file, 'text');
    render(<RecordFiles />);
    await choose('Restore a player archive…', file);
    expect(area().getByRole('alert')).toHaveTextContent('larger than 256 MiB');
    expect(read).not.toHaveBeenCalled();
  });
});

describe('restoring a training record', () => {
  it('counts what it added, updated and already had', async () => {
    render(<RecordFiles />);
    sent.mockResolvedValueOnce(reply(imported));
    await choose('Restore a training record…', new File(['{}'], 'record.json'));
    expect(area().getByRole('status')).toHaveTextContent('Training record restored. New records: 4. Updated: 3. Already here: 5.');
    sent.mockResolvedValueOnce(reply({ added: { puzzle_runs: 0 }, already_present: { puzzle_runs: 9 }, finished: {}, brought_forward: {} }));
    await choose('Restore a training record…', new File(['{}'], 'record.json'));
    expect(area().getByRole('status')).toHaveTextContent('Nothing to add');
  });

  it.each([
    [400, 'Invalid training record: this training record belongs to another player', 'not a training record of yours'],
    [409, 'Training record conflicts with this Spot64: it names the game g', 'does not fit the games and lessons'],
    [413, 'The training record is too large', 'larger than 64 MiB'],
    [403, 'Player bearer token does not match', 'right player profile'],
  ])('explains a %i refusal in plain words', async (status, detail, words) => {
    render(<RecordFiles />);
    refuse(detail, status);
    await choose('Restore a training record…', new File(['{}'], 'record.json'));
    const alert = area().getByRole('alert');
    expect(alert).toHaveTextContent(`Couldn't restore the training record.`);
    expect(alert).toHaveTextContent(words);
    expect(alert).toHaveTextContent(detail);
  });
});
