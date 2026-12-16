import { useEffect, useId, useRef } from 'react';
import type { ProsePageRead } from '../api/types';
import { BUILTIN_PATH_LABEL } from '../labels';
import { BoardPicture } from './BoardPicture';
import { PackPageDetails, type PackPageLink } from './PackPageDetails';
import { Button, Panel } from './Primitives';
import './Study.css';

const PIECES = { k: 'king', q: 'queen', r: 'rook', b: 'bishop', n: 'knight', p: 'pawn' } as const;

/** A diagram in words for screen readers: the side to move, then each side's pieces on their squares. */
function diagramName(fen: string): string {
  const [placement, turn] = fen.split(' ');
  const squares: Record<string, string[]> = {};
  placement.split('/').forEach((row, rank) => {
    let file = 0;
    for (const code of row) {
      if (/\d/.test(code)) {
        file += Number(code);
        continue;
      }
      (squares[code] ??= []).push(`${'abcdefgh'[file]}${8 - rank}`);
      file += 1;
    }
  });
  const side = (white: boolean) => Object.entries(PIECES).flatMap(([letter, name]) => {
    const found = squares[white ? letter.toUpperCase() : letter];
    // Squares in board order: by file, then by rank ("pawns a2, b2, …, e4, f2").
    return found ? [`${found.length > 1 ? `${name}s` : name} ${[...found].sort().join(', ')}`] : [];
  }).join('; ');
  return `Diagram, ${turn === 'w' ? 'White' : 'Black'} to move. White: ${side(true)}. Black: ${side(false)}.`;
}

/** A course's prose page: the author's text and still diagrams. It never decides an answer. */
export function PackProsePage({ page, previous, next, linkTo, onClose }: {
  page: ProsePageRead;
  /** The nearest pages before and after this one that can open. */
  previous: PackPageLink | null;
  next: PackPageLink | null;
  linkTo: (pageId: string) => PackPageLink | null;
  onClose: () => void;
}) {
  const headingId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, [page.id]);
  return <Panel aria-labelledby={headingId} className="pack-prose">
    <p className="eyebrow">{page.chapter_title}</p>
    <h2 id={headingId} ref={heading} tabIndex={-1}>{page.title}</h2>
    <p className="meta">{page.builtin ? BUILTIN_PATH_LABEL
      : <>Community pack: {page.pack_title} · Author: {page.author}. The author’s text: Spot64 did not check it.</>}</p>
    {page.blocks.map((block, index) => block.fen === null
      ? <p key={index} className="pack-prose__text">{block.text}</p>
      : <figure key={index} className="pack-prose__diagram">
        <div role="img" aria-label={diagramName(block.fen)}>
          <BoardPicture ranks={block.fen.split(' ')[0]} />
        </div>
        {block.caption && <figcaption>{block.caption}</figcaption>}
      </figure>)}
    <PackPageDetails pageId={page.id} concepts={page.concepts} prerequisites={page.prerequisites} licence={page.licence} linkTo={linkTo} />
    <nav className="study-next" aria-label="Pages of this pack">
      {previous && <Button onClick={previous.open}>Previous: {previous.title}</Button>}
      {next && <Button variant="primary" onClick={next.open}>Next: {next.title}</Button>}
      <Button onClick={onClose}>{page.builtin ? 'Back to the unit' : 'Back to lesson packs'}</Button>
    </nav>
  </Panel>;
}
