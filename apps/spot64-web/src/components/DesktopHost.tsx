import { useEffect, useRef, useState, type ReactNode } from 'react';
import { flushSync } from 'react-dom';
import App from '../App';
import { initializeDesktop, refreshDesktopConnection, restartDesktopServer, showServerLog } from '../platform';
import { startupDetails, startupFailure, startupWords, type StartupFailure } from '../errorWords';
import { BrandMark } from './BrandMark';
import { Button, LoadingLine, Panel, StatusLine } from './Primitives';
import { FeedbackPanel } from './FeedbackPanel';
import { ErrorNotice } from './ErrorNotice';

export function DesktopHost() {
  const [error, setError] = useState<StartupFailure | null>(null);
  const [smokeScreen, setSmokeScreen] = useState(false);
  const [ready, setReady] = useState(false);
  const startup = useRef<Promise<void> | null>(null);
  const [restarting, setRestarting] = useState(false);
  const [reporting, setReporting] = useState(false);
  const [notice, setNotice] = useState<ReactNode>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let stopped = false;
    startup.current ??= initializeDesktop(smoke => {
      // Move to the fresh smoke identity before releasing the old screen's requests.
      if (smoke) flushSync(() => setSmokeScreen(true));
      setReady(true);
    });
    void startup.current.catch(failure => {
      if (!stopped) setError(startupFailure(failure));
    });
    return () => { stopped = true; };
  }, []);

  useEffect(() => {
    if (!ready || error !== null) return;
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
  }, [error, ready]);

  useEffect(() => {
    if (reporting) document.getElementById('settings-feedback')?.focus();
  }, [reporting]);

  async function restart() {
    setRestarting(true);
    setNotice(null);
    try {
      await restartDesktopServer();
      setReady(true);
      setError(null);
      setReporting(false);
    } catch (failure) {
      setError(startupFailure(failure));
      heading.current?.focus();
    } finally {
      setRestarting(false);
    }
  }

  if (error === null) return <App key={smokeScreen ? 'smoke' : 'app'} />;
  const words = startupWords[error.kind];
  async function perform(action: string, operation: () => Promise<void>) {
    setNotice(null);
    try { await operation(); }
    catch (failure) { setNotice(<ErrorNotice error={failure} action={action} compact />); }
  }
  return (
    <main className="desktop-failure">
      <Panel>
        <div className="desktop-failure__brand app-brand"><BrandMark /><span>Spot64</span></div>
        <h1 ref={heading} tabIndex={-1}>Spot64 couldn't start</h1>
        <p>Your games and progress are safe.</p>
        <div role="alert"><p>{error.kind === 'unknown' ? words.suggestion : `${words.sentence} ${words.suggestion}`}</p></div>
        <div className="desktop-failure__actions">
          <Button variant="primary" disabled={restarting} onClick={() => { void restart(); }}>
            {restarting ? 'Trying again…' : 'Try again'}
          </Button>
          <Button disabled={restarting} onClick={() => { void perform('show the log file', showServerLog); }}>Show log file</Button>
          <Button onClick={() => { setReporting(true); }}>Report a problem</Button>
          <Button onClick={() => { void perform('copy start-up details', async () => { await navigator.clipboard.writeText(startupDetails(error)); setNotice('Start-up details copied.'); }); }}>Copy start-up details</Button>
        </div>
        {restarting && <LoadingLine>Opening Spot64…</LoadingLine>}
        {notice && <StatusLine kind={typeof notice === 'string' ? 'status' : 'error'}>{notice}</StatusLine>}
        {reporting && <FeedbackPanel key={error.kind} initialSummary="Spot64 couldn't start" initialDetails={words.sentence} />}
      </Panel>
    </main>
  );
}
