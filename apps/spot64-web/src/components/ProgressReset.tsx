import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useRef, useState } from 'react';
import { ApiClient } from '../api/client';
import { clearStoredAnalysis } from './analysisStorage';
import { Button, Field, LoadingLine, Panel, StatusLine } from './Primitives';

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
      <p>Reset your practice and progress. You cannot undo this.</p>
      <div className="settings-reset__scope">
      <p>You lose puzzle and lesson results, ratings, streaks, skills, achievements, review schedules, test answers and practice in progress. Train can offer you the first test again.</p>
      <p>{deleteAllGames ? 'You also lose saved games and analyses.' : 'You keep saved games and analyses.'} Your player, imports, settings and goals stay.</p>
      </div>
      {stage === 'idle' ? (
        <Button onClick={() => setStage('confirm')}>Reset learning progress…</Button>
      ) : stage === 'complete' ? (
        <>
          <StatusLine>{deleteAllGames ? 'Learning progress reset successfully. All saved games and their analyses were deleted. Your account, libraries and settings were kept.' : 'Learning progress reset successfully. Your account, games, analyses, libraries and settings were kept.'}</StatusLine>
          <p>Reopen Spot64 to start practising again. Reopen any other Spot64 windows too.</p>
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
          {pending ? <LoadingLine>Resetting learning progress…</LoadingLine> : null}
          {error ? <StatusLine kind="error">{error} Reload to check whether the reset finished before trying again.</StatusLine> : null}
        </div>
      )}
    </Panel>
  );
}
