import { useEffect, useRef, useState, type ReactNode } from 'react';
import App from '../App';
import { refreshDesktopConnection, restartDesktopServer, showServerLog } from '../platform';
import { startupDetails, startupFailure, startupWords, type StartupFailure } from '../errorWords';
import { BrandMark } from './BrandMark';
import { Button, Panel, StatusLine } from './Primitives';
import { FeedbackPanel } from './FeedbackPanel';
import { errorNotice } from './ErrorNotice';

export function DesktopHost({ initialError }: { initialError: StartupFailure | null }) {
  const [error, setError] = useState(initialError);
  const [restarting, setRestarting] = useState(false);
  const [reporting, setReporting] = useState(false);
  const [notice, setNotice] = useState<ReactNode>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (error !== null) return;
    let stopped = false;
    let timer: number;
    const poll = async () => {
      try {
        await refreshDesktopConnection();
        if (!stopped) timer = window.setTimeout(() => { void poll(); }, 1_000);
      } catch (failure) {
        if (!stopped) setError(startupFailure(failure));
      }
    };
    timer = window.setTimeout(() => { void poll(); }, 1_000);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [error]);

  useEffect(() => {
    if (reporting) document.getElementById('settings-feedback')?.focus();
  }, [reporting]);

  async function restart() {
    setRestarting(true);
    setNotice(null);
    try {
      await restartDesktopServer();
      setError(null);
      setReporting(false);
    } catch (failure) {
      setError(startupFailure(failure));
      heading.current?.focus();
    } finally {
      setRestarting(false);
    }
  }

  if (error === null) return <App />;
  const words = startupWords[error.kind];
  const technical = startupDetails(error);
  async function perform(action: string, operation: () => Promise<void>) {
    setNotice(null);
    try { await operation(); }
    catch (failure) { setNotice(errorNotice(failure, action)); }
  }
  return (
    <main className="desktop-failure">
      <Panel>
        <div className="desktop-failure__brand app-brand"><BrandMark /><span>Spot64</span></div>
        <h1 ref={heading} tabIndex={-1}>Spot64 couldn't start</h1>
        <p>Your games and progress are safe on this computer. Try again. If Spot64 still won't start, send us the log so we can fix it.</p>
        <div role="alert"><p>{error.kind === 'unknown' ? words.suggestion : `${words.sentence} ${words.suggestion}`}</p></div>
        <div className="desktop-failure__actions">
          <Button variant="primary" disabled={restarting} onClick={() => { void restart(); }}>
            {restarting ? 'Trying again…' : 'Try again'}
          </Button>
          <Button disabled={restarting} onClick={() => { void perform('show the log file', showServerLog); }}>Show log file</Button>
          <Button onClick={() => { setReporting(true); }}>Report a problem</Button>
        </div>
        {restarting && <p role="status">Starting Spot64. This can take up to 30 seconds.</p>}
        <details>
          <summary>Technical details</summary>
          <pre>{technical}</pre>
          <Button onClick={() => { void perform('copy technical details', async () => { await navigator.clipboard.writeText(technical); setNotice('Technical details copied.'); }); }}>Copy</Button>
        </details>
        {notice && <StatusLine kind={typeof notice === 'string' ? 'status' : 'error'}>{notice}</StatusLine>}
        {reporting && <FeedbackPanel key={error.kind} initialSummary="Spot64 couldn't start" initialDetails={`Start-up failure: ${error.kind}`} />}
      </Panel>
    </main>
  );
}
