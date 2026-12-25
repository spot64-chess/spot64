import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useState } from 'react';
import { getStoredPlayerId } from '../api/client';
import { RepertoireApi } from '../api/repertoire';
import type { RepertoireDeviationReport } from '../api/types';
import { Button, LoadingLine } from './Primitives';

type Result = { report: RepertoireDeviationReport } | { error: ReactNode };

export function RepertoireDeviations({ repertoireId, blocked, practise }: {
  repertoireId: string;
  blocked: boolean;
  practise: (nodeId: number) => void;
}) {
  const [result, setResult] = useState<{ owner: string | null; value: Result }>();
  const [loading, setLoading] = useState(false);
  const value = result && result.owner === getStoredPlayerId() ? result.value : undefined;
  const report = value && 'report' in value ? value.report : undefined;
  const compare = async () => {
    const owner = getStoredPlayerId();
    setLoading(true);
    setResult(undefined);
    try {
      const comparison = await RepertoireApi.deviations(repertoireId);
      if (owner === getStoredPlayerId()) setResult({ owner, value: { report: comparison } });
    } catch (caught) {
      if (owner === getStoredPlayerId()) {
        setResult({ owner, value: { error: errorNotice(caught, 'compare your games') } });
      }
    } finally {
      setLoading(false);
    }
  };

  return <section aria-labelledby="repertoire-compare-title">
    <h3 id="repertoire-compare-title">Compare with your games</h3>
    <p>See where your imported games left this repertoire. Games you played against Spot64 are not included.</p>
    <Button disabled={blocked || loading} onClick={() => void compare()}>Compare with your games</Button>
    {loading && <LoadingLine>Comparing your games…</LoadingLine>}
    {value && 'error' in value && <p role="alert">{value.error}</p>}
    {report && <>
      <p>{report.covered_games} {report.covered_games === 1 ? 'game reached' : 'games reached'} this repertoire; {report.uncovered_games} did not.</p>
      {!report.covered_games && !report.uncovered_games && <p>None of your imported games can be compared yet.</p>}
      {!!report.covered_games && !report.deviations.length && <p>Your games followed your saved lines every time.</p>}
      {!!report.deviations.length && <ol aria-label="Where your games left this repertoire, most often first">
        {report.deviations.map(move => <li key={`${move.node_id}:${move.uci}:${move.played_by}`}>
          {move.played_by === 'you' ? 'You' : 'Your opponent'} played {move.san} instead, in {move.games} {move.games === 1 ? 'game' : 'games'}.{' '}
          <Button disabled={blocked} onClick={() => practise(move.node_id)}>Practise before {move.san}</Button>
        </li>)}
      </ol>}
    </>}
  </section>;
}
