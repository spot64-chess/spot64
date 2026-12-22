import type { ReactNode } from 'react';
import { useEffect, useRef, useState } from 'react';
import { ApiRequestError, getActivePlayerId, setActivePlayerId } from '../api/client';
import { PlayerRecordsApi } from '../api/playerRecords';
import type { TrainingRecordImport } from '../api/playerRecords';
import { saveFile } from '../utils/saveFile';
import { errorNotice } from './ErrorNotice';
import { Button, Panel, StatusLine } from './Primitives';
import { Rules } from './Study';

type Job = 'save-archive' | 'restore-archive' | 'save-training' | 'restore-training';
type Outcome = { kind: 'status' | 'error'; message: ReactNode };

function readPlayer(): string | null {
  try { return getActivePlayerId(); } catch { return null; }
}

/** Save under a dated name, such as `spot64-player-archive-2026-12-22.json`, and say where to look. */
function save(kind: string, file: Blob): string {
  const now = new Date();
  const day = [now.getFullYear(), now.getMonth() + 1, now.getDate()].map(part => String(part).padStart(2, '0')).join('-');
  const name = `spot64-${kind}-${day}.json`;
  saveFile(name, file);
  return `Saved ${name} to your downloads.`;
}

function count(sections: Record<string, number>): number {
  return Object.values(sections).reduce((total, value) => total + value, 0);
}

function restoredText(result: TrainingRecordImport): string {
  const added = count(result.added);
  const updated = count(result.finished) + count(result.brought_forward);
  if (!added && !updated) return 'Nothing to add: Spot64 already has everything in this training record.';
  return `Training record restored. New records: ${added}. Updated: ${updated}. Already here: ${count(result.already_present)}.`;
}

function FileButton({ label, disabled, onFile }: { label: string; disabled: boolean; onFile: (file: File) => void }) {
  const input = useRef<HTMLInputElement>(null);
  return <>
    <Button disabled={disabled} onClick={() => input.current?.click()}>{label}</Button>
    <input ref={input} type="file" accept=".json,application/json" hidden aria-label={label} disabled={disabled} onChange={event => {
      const file = event.target.files?.[0];
      event.target.value = '';
      if (file) onFile(file);
    }} />
  </>;
}

export function RecordFiles({ reload = () => window.location.reload() }: { reload?: () => void }) {
  const [playerId, setPlayerId] = useState(readPlayer);
  const [job, setJob] = useState<Job | null>(null);
  const [archive, setArchive] = useState<Outcome | null>(null);
  const [training, setTraining] = useState<Outcome | null>(null);
  const [replacing, setReplacing] = useState<{ playerId: string; file: File } | null>(null);
  const [restored, setRestored] = useState<string | null>(null);
  const cancelButton = useRef<HTMLButtonElement>(null);
  const reloadButton = useRef<HTMLButtonElement>(null);
  const busy = job !== null;

  useEffect(() => {
    const refresh = () => setPlayerId(readPlayer());
    window.addEventListener('storage', refresh);
    window.addEventListener('focus', refresh);
    return () => {
      window.removeEventListener('storage', refresh);
      window.removeEventListener('focus', refresh);
    };
  }, []);
  useEffect(() => { if (replacing) cancelButton.current?.focus(); }, [replacing]);
  useEffect(() => { if (restored) reloadButton.current?.focus(); }, [restored]);

  async function run(next: Job, show: (outcome: Outcome | null) => void, action: string, work: () => Promise<Outcome | null>) {
    setJob(next);
    show(null);
    try { show(await work()); }
    catch (cause) { show({ kind: 'error', message: errorNotice(cause, action) }); }
    finally { setJob(null); }
  }

  const saveArchive = (id: string) => run('save-archive', setArchive, 'save the player archive', async () => {
    const { file, notice } = await PlayerRecordsApi.saveArchive(id);
    const saved = save('player-archive', file);
    return { kind: 'status', message: notice === null ? saved : <>{saved} {notice}</> };
  });
  const saveTraining = (id: string) => run('save-training', setTraining, 'save the training record', async () => {
    return { kind: 'status', message: save('training-record', await PlayerRecordsApi.saveTrainingRecord(id)) };
  });
  const restoreTraining = (id: string, file: File) => run('restore-training', setTraining, 'restore the training record', async () => (
    { kind: 'status', message: restoredText(await PlayerRecordsApi.restoreTrainingRecord(id, file)) }
  ));
  const restoreArchive = (file: File, agreedPlayer?: string) => run('restore-archive', setArchive, 'restore the player archive', async () => {
    setReplacing(null);
    const archived = agreedPlayer ?? await PlayerRecordsApi.archivePlayerId(file);
    // Restoring opens the archive's player, so leaving a different one needs a yes first.
    if (agreedPlayer === undefined && playerId !== null && playerId !== archived) {
      setReplacing({ playerId: archived, file });
      return null;
    }
    let result = 'Player archive restored.';
    try { await PlayerRecordsApi.restoreArchive(archived, file); }
    catch (cause) {
      // The key was right and the player is here already: the yes to switch still stands.
      if (agreedPlayer === undefined || !(cause instanceof ApiRequestError) || cause.code !== 'archive_player_exists') throw cause;
      result = 'This player was already in Spot64, so the archive changed nothing. Spot64 now opens this player.';
    }
    setActivePlayerId(archived);
    setPlayerId(archived);
    setRestored(result);
    return null;
  });

  return <Panel id="settings-record-files" tabIndex={-1} title="Save and restore your record" className="settings-stack">
    <p>Keep a copy of your games and training as files on your computer. Nothing is sent anywhere.</p>
    <section className="settings-stack" aria-label="Player archive" aria-busy={job === 'save-archive' || job === 'restore-archive'}>
      <h3>Player archive</h3>
      <p>Everything of yours: games, analyses, lessons, schedules and progress. Restore it when Spot64 no longer has you as a player, for example after its data was lost.</p>
      {restored ? <>
        <StatusLine>{restored}</StatusLine>
        <Button ref={reloadButton} variant="primary" onClick={reload}>Continue and reload</Button>
      </> : <>
        <div className="settings-actions">
          {playerId !== null ? <Button disabled={busy} onClick={() => void saveArchive(playerId)}>{job === 'save-archive' ? 'Saving…' : 'Save player archive'}</Button> : null}
          <FileButton label={job === 'restore-archive' ? 'Restoring…' : 'Restore a player archive…'} disabled={busy} onFile={file => void restoreArchive(file)} />
        </div>
        {replacing ? <div role="group" aria-label="Confirm restoring another player" className="settings-stack">
          <p>This archive is of another player. After restoring it, Spot64 opens that player instead of the current one. Save an archive of the current player first: restoring it is the way back.</p>
          <div className="settings-actions">
            <Button disabled={busy} onClick={() => void restoreArchive(replacing.file, replacing.playerId)}>Restore and switch player</Button>
            <Button ref={cancelButton} disabled={busy} onClick={() => setReplacing(null)}>Cancel</Button>
          </div>
        </div> : null}
      </>}
      {archive ? <StatusLine kind={archive.kind}>{archive.message}</StatusLine> : null}
    </section>
    {playerId !== null ? <section className="settings-stack" aria-label="Training record" aria-busy={job === 'save-training' || job === 'restore-training'}>
      <h3>Training record</h3>
      <p>Your review schedules and every review, without your games. Restoring one adds the training that is missing here and never counts a review twice, for example after you went back to an older copy of your data.</p>
      <div className="settings-actions">
        <Button disabled={busy} onClick={() => void saveTraining(playerId)}>{job === 'save-training' ? 'Saving…' : 'Save training record'}</Button>
        <FileButton label={job === 'restore-training' ? 'Restoring…' : 'Restore a training record…'} disabled={busy} onFile={file => void restoreTraining(playerId, file)} />
      </div>
      {training ? <StatusLine kind={training.kind}>{training.message}</StatusLine> : null}
    </section> : null}
    <Rules title="What the files hold and where they fit">
      <ul>
        <li>Both files hold your own data. Keep them private, like your games.</li>
        <li>Only the app or browser that saved a player archive can restore it, because it keeps the key that proves the archive is yours. Clearing the browser's stored data removes that key.</li>
        <li>A player archive does not include lesson pack files. Save those from <strong>Library → Community lesson packs</strong>.</li>
        <li>A restored game that was still being played keeps its clock, so time away from it counts.</li>
        <li>An archive can be up to 256 MiB and a training record up to 64 MiB to be restored.</li>
        <li>A file from an older version of Spot64 can be restored; a file from a newer one needs an update first.</li>
      </ul>
    </Rules>
  </Panel>;
}
