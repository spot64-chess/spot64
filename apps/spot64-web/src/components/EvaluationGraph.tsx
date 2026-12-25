import { Button } from './Primitives';
import { useState } from 'react';
import './EvaluationGraph.css';

export interface EvaluationPoint {
  /** The position this point opens. */
  id: number;
  label: string;
  probability: number | null;
  band?: string | null;
  moment?: boolean;
}

interface Props {
  title: string;
  points: EvaluationPoint[];
  selected: number;
  onSelect: (id: number) => void;
  testId: string;
}

const percent = (value: number) => `${(value * 100).toFixed(1)}%`;

function gradeOf(band: EvaluationPoint['band']) {
  return band === 'inaccuracy' || band === 'mistake' || band === 'blunder' ? band : null;
}

/** White's chances through the line. A click anywhere opens the nearest move. */
export function EvaluationGraph({ title, points, selected, onSelect, testId }: Props) {
  const [hovered, setHovered] = useState<number | null>(null);
  const last = Math.max(1, points.length - 1);
  const x = (index: number) => 100 * index / last;
  const y = (probability: number) => 100 - 100 * probability;
  // One shape per run of scored moves: a gap is an unknown score, not an equal one.
  const runs: { index: number; probability: number }[][] = [];
  points.forEach(({ probability }, index) => {
    if (probability === null) return;
    if (index > 0 && points[index - 1].probability !== null) runs[runs.length - 1].push({ index, probability });
    else runs.push([{ index, probability }]);
  });
  const trace = (run: typeof runs[number]) => run.map(point => `${x(point.index).toFixed(2)},${y(point.probability).toFixed(2)}`).join('L');
  const line = runs.map(run => `M${trace(run)}`).join(' ');
  const area = runs.map(run => `M${x(run[0].index).toFixed(2)},100L${trace(run)}L${x(run[run.length - 1].index).toFixed(2)},100Z`).join(' ');
  const nearest = (event: React.MouseEvent<HTMLElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    return Math.max(0, Math.min(points.length - 1, Math.round((event.clientX - box.left) / Math.max(1, box.width) * last)));
  };
  const selectedIndex = points.findIndex(point => point.id === selected);
  const read = points[hovered ?? -1] ?? points[selectedIndex];
  const grade = gradeOf(read?.band);

  return <figure className="evaluation-graph">
    <figcaption>
      <span className="evaluation-graph__title">{title}</span>
      <span className="evaluation-graph__read" aria-hidden="true">{read && `${read.label}${grade ? ` · ${grade}` : ''} · ${read.probability === null ? 'no score' : percent(read.probability)}`}</span>
    </figcaption>
    <div className="evaluation-graph__plot" role="group" aria-label="White’s chance of winning by move"
      onMouseMove={event => setHovered(nearest(event))} onMouseLeave={() => setHovered(null)}
      onClick={event => onSelect(points[nearest(event)].id)}>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <path className="evaluation-graph__area" d={area} />
        <line className="evaluation-graph__even" x1="0" x2="100" y1="50" y2="50" />
        <path className="evaluation-graph__line" d={line} />
      </svg>
      {hovered !== null && <span className="evaluation-graph__cursor" style={{ insetInlineStart: `${x(hovered)}%` }} />}
      {selectedIndex >= 0 && <span className="evaluation-graph__cursor" data-selected style={{ insetInlineStart: `${x(selectedIndex)}%` }} />}
      {points.map((point, index) => {
        const text = point.probability === null ? 'probability unavailable' : `${percent(point.probability)} White win probability`;
        const grade = gradeOf(point.band);
        return <Button key={point.id} type="button" data-testid={`${testId}-${index}`}
          className="evaluation-graph__point" aria-label={`${point.label}${grade ? `, ${grade}` : ''}, ${text}${point.moment ? ', retry' : ''}`}
          aria-pressed={point.id === selected} tabIndex={index === Math.max(0, selectedIndex) ? 0 : -1}
          data-band={point.band ?? undefined} data-moment={point.moment || undefined} data-unscored={point.probability === null || undefined}
          style={{ insetInlineStart: `${x(index)}%`, top: `${point.probability === null ? 100 : y(point.probability)}%` }}
          onClick={event => { event.stopPropagation(); onSelect(point.id); }}
          onKeyDown={event => {
            if (event.key !== 'Enter' && event.key !== ' ') return;
            event.preventDefault();
            onSelect(point.id);
          }} />;
      })}
    </div>
  </figure>;
}
