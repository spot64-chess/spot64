import { useId, useMemo } from 'react';
import { Chess, type Square } from 'chess.js';
import type { Visualization } from '../api/types';
import { DRAWN_COMMANDS } from './boardCommands';

type Arrow = Extract<Visualization, { command: 'draw_arrow' }>;
type SquareMark = Extract<Visualization, { command: 'highlight_square' | 'highlight_region' | 'highlight_piece' }>;

function annotationKind(visualization: Arrow, game: Chess | null, arrow: number) {
  if ('intent' in visualization) return visualization.intent === 'played' ? 'threat' : 'best';
  const origin = visualization.origin;
  const piece = /^[a-h][1-8]$/.test(origin) ? game?.get(origin as Square) : undefined;
  if (piece && piece.color !== game?.turn()) return 'threat';
  return arrow > 1 ? 'alternative' : 'best';
}

const SQUARE_MARKS: string[] = ['highlight_square', 'highlight_region', 'highlight_piece'];
const isSquareMark = (v: Visualization): v is SquareMark => SQUARE_MARKS.includes(v.command);
const marked = (v: Visualization): string[] => 'square' in v ? [v.square] : 'squares' in v ? v.squares : [];

const annotationColours = { best: 'var(--annotation-best)', threat: 'var(--annotation-threat)', alternative: 'var(--annotation-alternative)' } as const;
const annotationNames = { best: 'Main move', threat: 'Threat', alternative: 'Alternative' } as const;

function defenders(fen: string, target: string): string[] {
    const game = new Chess(fen);
    if (!/^[a-h][1-8]$/.test(target)) return [];
    const square = target as Square;
    const piece = game.get(square);
    if (!piece) return [];
    return game.attackers(square, piece.color).filter(origin => {
      // A pinned piece cannot legally recapture on the defended square.
      const probe = new Chess(fen);
      const defender = probe.remove(origin);
      if (!defender) return false;
      if (piece.type !== 'k') {
        probe.remove(square);
        probe.put(defender, square);
      }
      const king = probe.board().flat().find(p => p?.type === 'k' && p.color === piece.color);
      return !!king && !probe.isAttacked(king.square, piece.color === 'w' ? 'b' : 'w');
    });
}

export function VisualizationDescriptions({ visualizations, fen }: { visualizations: Visualization[]; fen: string }) {
  const hasArrow = visualizations.some(v => v.command === 'draw_arrow' && !('intent' in v));
  const game = useMemo(() => hasArrow ? new Chess(fen, { skipValidation: true }) : null, [fen, hasArrow]);
  const graphical = visualizations.filter(v => DRAWN_COMMANDS.includes(v.command))
    // Square marks that say the same thing read as one line naming every square.
    .reduce<Visualization[]>((merged, v) => {
      const same = isSquareMark(v)
        ? merged.find((item): item is SquareMark => item.command === v.command && item.description === v.description) : undefined;
      if (!same) return [...merged, v];
      const squares = [...new Set([...marked(same), ...marked(v)])];
      const named: SquareMark = same.command === 'highlight_region'
        ? { ...same, squares } : { command: same.command, description: same.description, squares };
      return merged.map(item => item === same ? named : item);
    }, []);
  if (!graphical.length) return null;
  let arrow = 0;
  return <ul aria-label="Board annotations" className="board-annotation-text">
    {graphical.map((v, index) => {
      if (v.command === 'draw_arrow') arrow += 1;
      const label = v.command === 'draw_arrow' ? String(arrow) : undefined;
      const squares = marked(v);
      const kind = v.command === 'draw_arrow' ? annotationKind(v, game, arrow) : null;
      const prefix = label && !v.description.trimStart().startsWith(`${label}.`) ? `${label}. ` : '';
      return <li key={index}>{kind && !('intent' in v) ? `${annotationNames[kind]}: ` : ''}{prefix}{v.description}
        {v.command === 'draw_arrow' ? ` (${v.origin} to ${v.target})` : squares.length && !squares.every(square => v.description.includes(square)) ? ` (${squares.join(', ')})` : ''}
        {v.command === 'draw_defence_map' && squares.map(square => {
          const origins = defenders(fen, square);
          return <span key={square}> {square}: {origins.length ? `defended by ${origins.join(', ')}` : 'no legal defenders'}.</span>;
        })}
      </li>;
    })}
  </ul>;
}

export function BoardVisualizations({ visualizations, orientation, fen }: { visualizations: Visualization[]; orientation: 'white' | 'black'; fen: string }) {
  const id = useId().replace(/:/g, '');
  const hasArrow = visualizations.some(v => v.command === 'draw_arrow' && !('intent' in v));
  const game = useMemo(() => hasArrow ? new Chess(fen, { skipValidation: true }) : null, [fen, hasArrow]);
  const point = (square?: string) => {
    if (!square || !/^[a-h][1-8]$/.test(square)) return null;
    const file = square.charCodeAt(0) - 97;
    const rank = Number(square[1]) - 1;
    return orientation === 'white' ? [file * 12.5 + 6.25, (7 - rank) * 12.5 + 6.25] : [(7 - file) * 12.5 + 6.25, rank * 12.5 + 6.25];
  };
  if (!visualizations.length) return null;
  let arrow = 0;
  return <svg aria-hidden="true" focusable="false" viewBox="0 0 100 100" className="board-visualizations">
    <defs>{(['best', 'threat', 'alternative'] as const).map(kind =>
      <marker key={kind} id={`${id}-${kind}`} markerWidth="4" markerHeight="4" refX="3" refY="2" orient="auto"><path d="M0,0 L4,2 L0,4 Z" fill={annotationColours[kind]} /></marker>)}</defs>
    {visualizations.map((v, index) => {
      if (v.command === 'draw_arrow') {
        arrow += 1;
        const from = point(v.origin); const to = point(v.target); const label = String(arrow);
        if (!from || !to) return null;
        if ('intent' in v) {
          const other = visualizations.find(item => item.command === 'draw_arrow' && 'intent' in item &&
            item.intent !== v.intent && item.origin === v.origin);
          const end = other?.command === 'draw_arrow' ? point(other.target) : null;
          if (end) {
            const dx = to[0] - from[0], dy = to[1] - from[1];
            const ox = end[0] - from[0], oy = end[1] - from[1];
            // Parallel queen, rook or bishop moves otherwise cover one another on the same ray.
            if (dx * oy === dy * ox && dx * ox + dy * oy > 0) {
              const shift = (v.intent === 'played' ? -1.6 : 1.6) / Math.hypot(dx, dy);
              from[0] -= shift * dy; from[1] += shift * dx;
              to[0] -= shift * dy; to[1] += shift * dx;
            }
          }
        }
        // Number the arrow near its destination: candidates can share an origin.
        const labelX = from[0] + (to[0] - from[0]) * 0.75;
        const labelY = from[1] + (to[1] - from[1]) * 0.75;
        const kind = annotationKind(v, game, arrow);
        return <g key={index} aria-label={`${label}: ${v.description}`}><line x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]} stroke={annotationColours[kind]} strokeWidth="1.4" strokeLinecap="round" markerEnd={`url(#${id}-${kind})`} opacity="0.8" /><circle cx={labelX} cy={labelY} r="2.7" fill="var(--ground)" /><text x={labelX} y={labelY} dy="1.3" textAnchor="middle" fontSize="3.8" fill="var(--ink)">{label}</text></g>;
      }
      if (v.command === 'draw_defence_map') {
        return <g key={index} aria-label={v.description}>{marked(v).flatMap(square => {
          const to = point(square);
          if (!to) return [];
          return defenders(fen, square).map(origin => {
            const from = point(origin)!;
            return <line key={`${origin}-${square}`} aria-label={`Defender ${origin} to ${square}`}
              x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]}
              stroke={annotationColours.alternative} strokeWidth="1.4" markerEnd={`url(#${id}-alternative)`} opacity="0.85" />;
          });
        })}</g>;
      }
      if (isSquareMark(v)) {
        return <g key={index} aria-label={v.description}>{marked(v).map(square => {
          const p = point(square); if (!p) return null;
          // A pulse grows the ring and shrinks it back twice, so the piece stands out without relying on colour.
          if (v.command === 'highlight_piece') return <g key={square} data-square={square} data-pulse={('pulse' in v && v.pulse) || undefined}>
            <circle data-ring="halo" cx={p[0]} cy={p[1]} r="5.2" stroke="var(--board-mark-halo)" strokeWidth="1.6" fill="var(--transparent)" />
            <circle data-ring="ring" cx={p[0]} cy={p[1]} r="5.2" stroke="var(--board-mark-ring)" strokeWidth="0.8" fill="var(--transparent)" />
          </g>;
          // The rings match the last-move square's: 2 px of light ring at the edge, then 2 px of dark ring, at any board size.
          // Each stroke is centred on the square's edge, so the clip keeps only its inner half.
          const clip = `${id}-${index}-${square}`;
          const box = { x: p[0] - 6.25, y: p[1] - 6.25, width: 12.5, height: 12.5 };
          return <g key={square} data-square={square}>
            <clipPath id={clip}><rect {...box} /></clipPath>
            <rect {...box} fill="var(--board-mark)" />
            <g clipPath={`url(#${clip})`} fill="var(--transparent)">
              <rect data-ring="ring" {...box} stroke="var(--board-mark-ring)" strokeWidth="8" vectorEffect="non-scaling-stroke" />
              <rect data-ring="halo" {...box} stroke="var(--board-mark-halo)" strokeWidth="4" vectorEffect="non-scaling-stroke" />
            </g>
          </g>;
        })}</g>;
      }
      return null;
    })}
  </svg>;
}
