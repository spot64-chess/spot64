import './EvaluationGraph.css';

/** White's share of the game in maple on walnut, beside the board. */
export function EvaluationBar({ probability, label }: { probability: number | null; label: string | null }) {
  const share = probability ?? 0.5;
  return <div className="evaluation-bar" role="img" data-unknown={probability === null || undefined}
    style={{ ['--share' as string]: share }}
    aria-label={probability === null ? 'Evaluation unknown' : `Evaluation${label ? ` ${label},` : ':'} ${Math.round(share * 100)}% for White`}>
    <span className="evaluation-bar__white" />
    {label && <span className="evaluation-bar__score" data-leads={share < 0.5 ? 'black' : 'white'} aria-hidden="true">{label}</span>}
  </div>;
}
