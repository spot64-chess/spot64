import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useEffect, useRef, useState } from 'react';
import { ApiClient } from '../api/client';
import type { PatternRecurrenceReport, RecurrencePeriod } from '../api/types';
import { codeLabel } from '../labels';
import { isDesktop, saveCoachPacket } from '../platform';
import { Panel } from './Primitives';
import { Rules } from './Study';

function Coverage({ values }: { values: Record<string, number> }) {
  return <ul>{Object.entries(values).map(([reason, count]) => <li key={reason}>
    {codeLabel(reason)}: {count}
  </li>)}</ul>;
}

function Period({ name, period, forCoach }: { name: string; period: RecurrencePeriod; forCoach: boolean }) {
  return <section aria-label={name}>
    <h4>{name}</h4>
    <p>{period.occurrences === null || period.per_100_moves === null ? 'Not enough games'
      : `${period.games} games, ${period.owner_moves} of ${forCoach ? 'their' : 'your'} moves: ${period.occurrences} times (${period.per_100_moves.toFixed(2)} per 100 moves)`}</p>
  </section>;
}

function PeriodDetails({ name, period }: { name: string; period: RecurrencePeriod }) {
  return <div>
    <p><strong>{name}</strong></p>
    {period.wilson_95_per_100 ? <p>95% Wilson interval: {period.wilson_95_per_100[0].toFixed(2)}–{period.wilson_95_per_100[1].toFixed(2)} per 100 moves</p> : null}
    <p>Coverage: {period.games} / {period.candidate_games} dated finished online games eligible.</p>
    <Coverage values={period.excluded} />
  </div>;
}

export function PatternRecurrencePanel({ playerId }: { playerId: string }) {
  const [report, setReport] = useState<PatternRecurrenceReport | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const [request, setRequest] = useState(0);
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<ReactNode>(null);
  const downloadRequest = useRef<AbortController | null>(null);

  useEffect(() => {
    setDownloading(false);
    setDownloadError(null);
    return () => { downloadRequest.current?.abort(); };
  }, [playerId]);

  async function downloadPacket() {
    const controller = new AbortController();
    downloadRequest.current = controller;
    setDownloading(true);
    setDownloadError(null);
    try {
      const blob = await ApiClient.getCoachPacket(playerId, controller.signal);
      if (controller.signal.aborted) return;
      if (isDesktop()) {
        const packet = await blob.arrayBuffer();
        if (!controller.signal.aborted) await saveCoachPacket(packet);
        return;
      }
      const url = URL.createObjectURL(blob);
      try {
        const link = document.createElement('a');
        link.href = url;
        link.download = 'spot64-coach-packet.zip';
        document.body.append(link);
        try {
          link.click();
        } finally {
          link.remove();
        }
      } finally {
        URL.revokeObjectURL(url);
      }
    } catch (cause) {
      if (!controller.signal.aborted) {
        setDownloadError(errorNotice(cause, 'download the coach packet'));
      }
    } finally {
      if (!controller.signal.aborted) setDownloading(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    setReport(null);
    setError(null);
    async function load() {
      try {
        const result = await ApiClient.getPatternRecurrence(playerId);
        if (!cancelled) setReport(result);
      } catch (cause) {
        if (!cancelled) setError(errorNotice(cause, 'load your pattern progress'));
      }
    }
    void load();
    return () => { cancelled = true; };
  }, [playerId, request]);

  return <Panel className="pattern-progress" title="Before and after practice" aria-label="Before and after practice">
    <p>How often a mistake shows up in your imported online games before and after you first practised it.</p>
    {error ? <div role="alert"><p>Pattern comparison unavailable: {error}</p></div> : null}
    {!report && !error ? <p role="status">Loading pattern comparison…</p> : null}
    {report ? <RecurrenceReportBody report={report} /> : null}
    <p>Download for your coach: a ZIP with these patterns and the positions from your games. Anyone you share it with sees those positions.</p>
    <div className="working-actions"><button onClick={() => void downloadPacket()} disabled={downloading}>
      {downloading ? 'Preparing…' : 'Download for your coach'}
    </button>
    <button onClick={() => setRequest(value => value + 1)}>{error ? 'Try again' : 'Refresh'}</button></div>
    {downloading ? <p role="status">Preparing your download…</p> : null}
    {downloadError ? <p role="alert">Coach packet unavailable: {downloadError}</p> : null}
  </Panel>;
}

/** The comparison itself; `forCoach` words it about the student. */
export function RecurrenceReportBody({ report, forCoach = false }: { report: PatternRecurrenceReport; forCoach?: boolean }) {
  const your = forCoach ? 'their' : 'your';
  return <>
    {report.patterns.length === 0 ? <p>{forCoach ? 'No recurring pattern practised yet.' : 'Practise a recurring pattern to see whether it shows up less in your games.'}</p> : null}
    {report.patterns.flatMap(pattern => pattern.first_training_at ? [<section key={pattern.code} aria-label={pattern.name}>
      <h3>{pattern.name}</h3>
      <p><strong>{pattern.status === 'comparison' ? 'Compared' : `Not enough games yet: needs ${report.minimum_games_per_period} games on each side with at least ${report.minimum_owner_moves_per_game} of ${your} moves; so far ${pattern.before.games} before and ${pattern.after.games} after.`}</strong></p>
      <p>First practised <time dateTime={pattern.first_training_at}>{new Date(pattern.first_training_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}</time></p>
      <div className="period-grid"><Period name="Before practice" period={pattern.before} forCoach={forCoach} />
        <Period name="After practice" period={pattern.after} forCoach={forCoach} /></div>
    </section>] : [])}
    {report.patterns.some(pattern => !pattern.first_training_at)
      ? <p>Not practised yet: {report.patterns.filter(pattern => !pattern.first_training_at).map(pattern => pattern.name).join(', ')}.</p>
      : null}
    <Rules title="How this is counted">
      <p>Games are grouped by the first completed practice attempt for each pattern since the learning reset, whether correct or incorrect. We use when games started (PGN UTC), {forCoach ? 'not when they were imported' : 'not when you imported them'}.</p>
      <p>Each side needs {report.minimum_games_per_period} finished, fully analysed games with at least {report.minimum_owner_moves_per_game} of {your} moves in each game. Missing evidence is unavailable, not zero.</p>
      <p>{report.caveat}</p>
      <p><strong>Library coverage and exclusions</strong></p>
      <Coverage values={report.coverage} />
      {report.patterns.map(pattern => <div key={pattern.code}>
        <p><strong>{pattern.name}</strong>: {pattern.reason}</p>
        <PeriodDetails name="Before practice" period={pattern.before} />
        <PeriodDetails name="After practice" period={pattern.after} />
      </div>)}
    </Rules>
  </>;
}

