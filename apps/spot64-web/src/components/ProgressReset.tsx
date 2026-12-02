import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useRef, useState } from 'react';
import { ApiClient } from '../api/client';
import { clearStoredAnalysis } from './analysisStorage';
import { Button, Field, Panel, StatusLine } from './Primitives';

const CONFIRMATION = 'RESET PROGRESS';
const reloadApplication = () => window.location.reload();

export function ProgressReset({ reload = reloadApplication }: { reload?: () => void }) {
  const [stage, setStage] = useState<'idle' | 'confirm' | 'complete'>('idle');
  const [confirmation, setConfirmation] = useState('');
  const [deleteAllGames, setDeleteAllGames] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ReactNode>(null);
  const locked = useRef(false);

  async function reset() {
    if (stage !== 'confirm' || confirmation !== CONFIRMATION || locked.current) return;
    locked.current = true;
    setPending(true);
    setError(null);
    try {
      await ApiClient.resetProgress(confirmation, deleteAllGames);
      // The Analysis Board's moves in this tab go with the reset.
      clearStoredAnalysis();
      setStage('complete');
    } catch (cause) {
      setError(errorNotice(cause, 'reset your progress'));
      locked.current = false;
    } finally {
      setPending(false);
    }
  }

  return (
    <Panel id="settings-reset" tabIndex={-1} className="settings-reset settings-stack" title="Reset learning progress">
      <p>Start learning again without deleting your account or imported libraries. Your saved games and analyses are kept unless you choose to delete them. This cannot be undone.</p>
      <div className="settings-reset__scope">
      <p><strong>Cleared:</strong> puzzle and lesson results, learning ratings and strength estimates, streaks, mastery, achievements and review schedules, including active learning sessions.{deleteAllGames ? ' All saved games and their analyses will also be deleted.' : ''}</p>
      <p><strong>Kept:</strong> your account and profile, {deleteAllGames ? '' : 'saved games and analyses, '}imported libraries, settings, appearance and configured goals.</p>
      </div>
      {stage === 'idle' ? (
        <Button onClick={() => setStage('confirm')}>Reset learning progress…</Button>
      ) : stage === 'complete' ? (
        <>
          <StatusLine>{deleteAllGames ? 'Learning progress reset successfully. All saved games and their analyses were deleted. Your account, libraries and settings were kept.' : 'Learning progress reset successfully. Your account, games, analyses, libraries and settings were kept.'}</StatusLine>
          <p>Continue to reload Spot64 with fresh learning state. Other open Spot64 tabs must also be reloaded before continuing.</p>
          <Button variant="primary" onClick={reload}>Continue and reload</Button>
        </>
      ) : (
        <div className="settings-stack" aria-busy={pending}>
          <label><input type="checkbox" checked={deleteAllGames} disabled={pending} onChange={event => {
            setDeleteAllGames(event.target.checked);
            setConfirmation('');
          }} /> Also delete all saved games and analyses</label>
          <Field
            label="Type RESET PROGRESS to confirm"
            hint={deleteAllGames
              ? 'Use the exact uppercase phrase. This confirmation will reset your learning progress and permanently delete all saved games and analyses.'
              : 'Use the exact uppercase phrase. Nothing is deleted until you press Permanently reset learning progress.'}
            value={confirmation}
            onChange={(event) => setConfirmation(event.target.value)}
            disabled={pending}
            autoComplete="off"
            spellCheck={false}
          />
          <Button
            variant="primary"
            disabled={pending || confirmation !== CONFIRMATION}
            onClick={() => { void reset(); }}
          >{pending ? 'Resetting learning progress…' : deleteAllGames ? 'Permanently reset learning progress and delete all games' : 'Permanently reset learning progress'}</Button>
          <Button disabled={pending} onClick={() => {
            setStage('idle');
            setConfirmation('');
            setDeleteAllGames(false);
            setError(null);
          }}>Cancel</Button>
          {pending ? <StatusLine>Reset in progress. Please wait for the server response.</StatusLine> : null}
          {error ? <StatusLine kind="error">Reset request failed: {error} No automatic retry was made. If the response was interrupted, the reset may already have completed; reload to check before trying again.</StatusLine> : null}
        </div>
      )}
    </Panel>
  );
}
