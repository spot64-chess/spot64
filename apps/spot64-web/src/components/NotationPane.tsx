import { Button } from './Primitives';
import { useEffect, useRef, useState, type ComponentPropsWithoutRef, type ReactNode } from 'react';
import { analysisLineEnd, analysisMoveLabel, type AnalysisTree } from './analysisTree';
import { MaterialLine } from './MaterialLine';
import { NOTATION_SIZES, readNotationStyle, saveNotationStyle } from '../notationStyle';
import { San } from './San';
import './NotationPane.css';

interface MoveExtras {
  /** Added to the list item, as data attributes. */
  item?: Record<`data-${string}`, string | undefined>;
  /** Added to the button of the move. */
  button?: ComponentPropsWithoutRef<'button'> & Record<`data-${string}`, string | undefined>;
  /** Shown after the move inside its button, in place of the symbol. */
  mark?: ReactNode;
  /** Read by a screen reader only, after the button. */
  note?: ReactNode;
}

interface Props extends Omit<ComponentPropsWithoutRef<'ol'>, 'onSelect'> {
  tree: AnalysisTree;
  selected: number;
  onSelect: (id: number) => void;
  /** Show "Initial position" as the first entry of the list. */
  initial?: boolean;
  /** Extra content of the main-line moves. */
  extras?: (id: number) => MoveExtras;
}

/** The number of a move as a score sheet prints it: "12." or "12…". */
function printedNumber(tree: AnalysisTree, id: number): string {
  const label = analysisMoveLabel(tree, id);
  return label.slice(0, label.indexOf(' ')).replace('...', '…');
}

const whiteMoved = (tree: AnalysisTree, id: number) => tree.nodes[tree.nodes[id].parent!].fen.split(' ')[1] === 'w';

function Symbol({ symbol }: { symbol?: string }) {
  return symbol ? <span className="notation-symbol" data-symbol={symbol}>{symbol}</span> : null;
}

/** One line of moves as text; a side line inside it is a block, one step further in. */
function VariationLine({ tree, start, selected, onSelect }: Pick<Props, 'tree' | 'selected' | 'onSelect'> & { start: number }) {
  const parts: ReactNode[] = [];
  let numbered = true;
  for (let id: number | undefined = start; id !== undefined; id = tree.nodes[id].children[0]) {
    const node = tree.nodes[id];
    const move = id;
    parts.push(<Button key={move} type="button" aria-current={selected === move ? 'step' : undefined}
      aria-label={`Variation: ${analysisMoveLabel(tree, move)}${node.symbol ?? ''}`} onClick={() => onSelect(move)}>
      {(numbered || whiteMoved(tree, move)) && <span className="notation-number">{printedNumber(tree, move)} </span>}
      <San>{node.san!}</San><Symbol symbol={node.symbol} />
    </Button>);
    numbered = false;
    if (node.comment) {
      parts.push(<span key={`c${move}`} className="notation-comment">{node.comment}</span>);
      numbered = true;
    }
    if (move !== start) {
      const sides = tree.nodes[node.parent!].children.slice(1);
      if (sides.length) numbered = true;
      parts.push(...sides.map(side => <Variation key={`v${side}`} tree={tree} start={side} selected={selected} onSelect={onSelect} />));
    }
  }
  return <>{parts}</>;
}

function Variation({ tree, start, selected, onSelect }: Pick<Props, 'tree' | 'selected' | 'onSelect'> & { start: number }) {
  return <div className="notation-variation" role="group" aria-label={`Variation from ${analysisMoveLabel(tree, start)}`}>
    <VariationLine tree={tree} start={start} selected={selected} onSelect={onSelect} />
  </div>;
}

/** The notation with its tabs, its zoom and the material line. */
export function NotationFrame({ fen, showDisplayControls = true, children, foot }: { fen: string; showDisplayControls?: boolean; children: ReactNode; foot?: ReactNode }) {
  const [style, setStyle] = useState(readNotationStyle);
  const change = (next: Parameters<typeof saveNotationStyle>[0]) => setStyle(saveNotationStyle(next).style);
  const view = (layout: typeof style.layout, label: string) => <Button type="button" aria-pressed={style.layout === layout}
    onClick={() => change({ layout })}>{label}</Button>;
  return <>
    {showDisplayControls && <div className="notation-head">
      <div className="notation-tabs" role="group" aria-label="Moves shown as">{view('notation', 'Notation')}{view('sheet', 'Score sheet')}</div>
      <div className="notation-zoom" role="group" aria-label="Size of the notation">
        <Button iconOnly type="button" aria-label="Smaller" title="Smaller" disabled={style.size <= NOTATION_SIZES.min} onClick={() => change({ size: Math.max(NOTATION_SIZES.min, style.size - NOTATION_SIZES.step) })}>A−</Button>
        <Button iconOnly type="button" aria-label="Larger" title="Larger" disabled={style.size >= NOTATION_SIZES.max} onClick={() => change({ size: Math.min(NOTATION_SIZES.max, style.size + NOTATION_SIZES.step) })}>A+</Button>
      </div>
    </div>}
    <div className="notation-body" data-layout={style.layout}>{children}</div>
    <MaterialLine fen={fen} />
    {foot}
  </>;
}

/** The moves: running text or a score sheet in two columns, with comments and variations between them. */
export function NotationPane({ tree, selected, onSelect, initial = false, extras, className = '', ...list }: Props) {
  const sheet = useRef<HTMLOListElement>(null);
  useEffect(() => {
    // Scroll the sheet only: the page and its board stay still.
    const reveal = () => {
      const current = sheet.current?.querySelector<HTMLElement>('[aria-current="step"]');
      if (!sheet.current || !current) return;
      const box = sheet.current.getBoundingClientRect();
      const move = current.getBoundingClientRect();
      if (move.top < box.top + 8) sheet.current.scrollTop -= box.top - move.top + 48;
      else if (move.bottom > box.bottom - 8) sheet.current.scrollTop += move.bottom - box.bottom + Math.min(48, box.height / 4);
    };
    reveal();
    // An explanation above takes height from the sheet, and the open move stays in view.
    if (!sheet.current || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(reveal);
    observer.observe(sheet.current);
    return () => observer.disconnect();
  }, [selected, tree]);

  const items: ReactNode[] = [];
  const end = analysisLineEnd(tree, 0);
  // Black's reply shares White's row, unless a comment or a variation stands between them.
  let shared = false;
  for (let id = 0; id !== end;) {
    const next = tree.nodes[id].children[0];
    const sides = tree.nodes[id].children.slice(1);
    const node = tree.nodes[next];
    const white = whiteMoved(tree, next);
    const extra = extras?.(next) ?? {};
    const comment = node.comment;
    const number = printedNumber(tree, next);
    const broken = Boolean(comment) || sides.length > 0;
    items.push(<li key={next} {...extra.item} data-side={white ? 'white' : 'black'}>
      {!white && !shared && <span className="notation-gap" aria-hidden="true">{number}</span>}
      <Button type="button" aria-label={extras ? undefined : `${analysisMoveLabel(tree, next)}${node.symbol ?? ''}`}
        {...extra.button} aria-current={selected === next ? 'step' : undefined} onClick={() => onSelect(next)}>
        <span className={white ? 'notation-number' : 'visually-hidden'}>{number}</span>
        {' '}<span className="notation-san"><San>{node.san!}</San></span>
        {extra.mark ?? <Symbol symbol={node.symbol} />}
      </Button>
      {extra.note}
      {comment && <p className="notation-comment">{comment}</p>}
      {sides.length > 0 && <div className="notation-variations">
        {sides.map(side => <Variation key={side} tree={tree} start={side} selected={selected} onSelect={onSelect} />)}
      </div>}
    </li>);
    shared = white && !broken;
    id = next;
  }
  return <ol {...list} ref={sheet} className={`notation-sheet ${className}`}>
    {initial && <li className="notation-initial">
      <Button type="button" aria-current={selected === 0 ? 'step' : undefined} onClick={() => onSelect(0)}>Initial position</Button>
    </li>}
    {items}
  </ol>;
}
