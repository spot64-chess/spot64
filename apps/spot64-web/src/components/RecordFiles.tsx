import type { ReactNode } from 'react';
import { useEffect, useRef, useState } from 'react';
import { ApiRequestError, getActivePlayerId, setActivePlayerId } from '../api/client';
import { PlayerRecordsApi } from '../api/playerRecords';
import type { TrainingRecordImport } from '../api/playerRecords';
import { saveFile } from '../utils/saveFile';
import { errorNotice } from './ErrorNotice';
import { Button, StatusLine } from './Primitives';
import { SettingsDialogRow } from './SettingsDialogRow';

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

  return <>
    {playerId !== null ? <SettingsDialogRow id="settings-save-record" title="Save a copy of your record" action="Save a copy…" note="Your files stay on this computer.">
      <div className="settings-stack">
        <p>Save a player archive with your games and progress, or a training record without your games. Save lesson packs from <strong>Library → Community lesson packs</strong>.</p>
        <p>Keep these files private.</p>
        <p>Clearing data in the copy of Spot64 that saved your archive deletes its recovery key.</p>
        <div className="settings-actions">
          <Button disabled={busy} onClick={() => void saveArchive(playerId)}>{job === 'save-archive' ? 'Saving…' : 'Save player archive'}</Button>
          <Button disabled={busy} onClick={() => void saveTraining(playerId)}>{job === 'save-training' ? 'Saving…' : 'Save training record'}</Button>
        </div>
        {archive ? <StatusLine kind={archive.kind}>{archive.message}</StatusLine> : null}
        {training ? <StatusLine kind={training.kind}>{training.message}</StatusLine> : null}
      </div>
    </SettingsDialogRow> : null}
    <SettingsDialogRow id="settings-restore-record" title="Restore a copy of your record" action="Restore a copy…" note="Choose a file on this computer."
      onClose={restored ? reload : undefined}>
      <div className="settings-stack">
        {restored ? <>
          <StatusLine>{restored}</StatusLine>
          <Button ref={reloadButton} variant="primary" onClick={reload}>Continue and reload</Button>
        </> : <>
          <p>Use the copy of Spot64 that saved the archive. Restore training to add only what is missing.</p>
          <p>If you restore an unfinished game, its clock still counts time away.</p>
          <div className="settings-actions">
            <FileButton label={job === 'restore-archive' ? 'Restoring archive…' : 'Restore a player archive…'} disabled={busy} onFile={file => void restoreArchive(file)} />
            {playerId !== null ? <FileButton label={job === 'restore-training' ? 'Restoring training…' : 'Restore a training record…'} disabled={busy} onFile={file => void restoreTraining(playerId, file)} /> : null}
          </div>
          {replacing ? <div role="group" aria-label="Confirm restoring another player" className="settings-stack">
            <p>Restoring this file switches to another player. Save your own archive first so you can switch back.</p>
            <div className="settings-actions">
              <Button disabled={busy} onClick={() => void restoreArchive(replacing.file, replacing.playerId)}>Restore and switch player</Button>
              <Button ref={cancelButton} disabled={busy} onClick={() => setReplacing(null)}>Cancel</Button>
            </div>
          </div> : null}
        </>}
        {archive ? <StatusLine kind={archive.kind}>{archive.message}</StatusLine> : null}
        {training ? <StatusLine kind={training.kind}>{training.message}</StatusLine> : null}
      </div>
    </SettingsDialogRow>
  </>;
}
