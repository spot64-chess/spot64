import { Button } from './Primitives';
import { useState, type ReactNode } from 'react';
import './Study.css';

export interface Figure {
  label: string;
  value: ReactNode;
  /** The sample behind the value, or what the value is not. */
  note?: ReactNode;
}

/** A felt plate in a walnut frame. It holds the few numbers that matter on a screen. */
export function FeltPlate({ figures, label }: { figures: Figure[]; label: string }) {
  return <dl className="stats-strip" aria-label={label}>
    {figures.map(figure => <div key={figure.label}>
      <dt>{figure.label}</dt>
      <dd><strong>{figure.value}</strong>{figure.note ? <span>{figure.note}</span> : null}</dd>
    </div>)}
  </dl>;
}

export interface MeterRow {
  label: string;
  /** From 0 to 1. Null shows no bar, because no value exists. */
  share: number | null;
  value: string;
  /** Needs a third column. */
  sample?: string;
}

/** One value per row, with its bar and the sample it comes from. */
export function MeterTable({ caption, columns, rows }: { caption: string; columns: [string, string, string?]; rows: MeterRow[] }) {
  return <table className="meter-table">
    <caption className="visually-hidden">{caption}</caption>
    <thead><tr><th scope="col">{columns[0]}</th><th scope="col">{columns[1]}</th>{columns[2] ? <th scope="col">{columns[2]}</th> : null}</tr></thead>
    <tbody>{rows.map(row => <tr key={row.label} data-empty={row.share === null || undefined}>
      <th scope="row">{row.label}</th>
      <td><span className="meter-table__value">{row.share === null ? null
        : <span className="meter-table__bar" aria-hidden="true"><span style={{ inlineSize: `${Math.min(1, Math.max(0, row.share)) * 100}%` }} /></span>}
        <span>{row.value}</span></span></td>
      {columns[2] ? <td>{row.sample}</td> : null}
    </tr>)}</tbody>
  </table>;
}

/** Counting rules and limits: one click away, so that the content comes first. */
export function Rules({ title = 'How this works', children }: { title?: string; children: ReactNode }) {
  return <details className="study-rules"><summary>{title}</summary><div>{children}</div></details>;
}

/** The first rows of a long record, and a button for the others. */
export function LongList<Item>({ items, noun, limit = 8, children }: {
  items: readonly Item[]; noun: string; limit?: number; children: (shown: readonly Item[]) => ReactNode;
}) {
  const [all, setAll] = useState(false);
  return <>
    {children(all ? items : items.slice(0, limit))}
    {items.length > limit ? <Button className="long-list__more" aria-expanded={all} onClick={() => setAll(value => !value)}>
      {all ? `Show the first ${limit} ${noun}` : `Show all ${items.length} ${noun}`}
    </Button> : null}
  </>;
}
