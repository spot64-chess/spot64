import type { ReactNode } from 'react';
import { Chess } from 'chess.js';
import { errorNotice } from './ErrorNotice';
import { useEffect, useId, useRef, useState } from 'react';
import { LessonPacksApi } from '../api/lessonPacks';
import type { LessonRead, PackCheckCreate, PackCheckRead, Visualization } from '../api/types';
import { BUILTIN_PATH_LABEL } from '../labels';
import { CoachBoard } from './CoachBoard';
import { BoardWithPanel } from './Layout';
import { PackPageDetails, type PackPageLink } from './PackPageDetails';
import { Button, Panel } from './Primitives';
import { revealedHintMarks } from './playbackFrames';
import { openBoardAnchor } from './useBoardFit';
import './Study.css';

export function PackLessonPlayer({ lesson, onClose, linkTo, previous, next }: {
  lesson: LessonRead;
  onClose: () => void;
  linkTo?: (pageId: string) => PackPageLink | null;
  previous?: PackPageLink | null;
  next?: PackPageLink | null;
}) {
  const [position, setPosition] = useState<PackCheckRead>({ accepted: false, fen: lesson.fen, ply: 0, reply: null, complete: false, hints: [], explanation: null, answer: null, comment: null, also_accepted: [] });
  // The moves played so far: the server walks the lesson from its start on every check.
  const played = useRef<string[]>([]);
  const [marks, setMarks] = useState<Visualization[]>();
  const line = useRef<Chess | null>(null);
  const [pgn, setPgn] = useState<string>();
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  const [message, setMessage] = useState<ReactNode>('');
  const headingId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const anchor = useRef<HTMLDivElement>(null);
  // The lesson opens below Library's other content: scroll it to where its board fits the window, then focus its heading.
  useEffect(() => {
    openBoardAnchor(anchor.current);
    heading.current?.focus({ preventScroll: true });
  }, []);
  async function check(input: Omit<PackCheckCreate, 'played'>) {
    if (locked.current || position.complete) return;
    locked.current = true;
    setBusy(true);
    setMessage('');
    try {
      const result = await LessonPacksApi.check(lesson.pack_id, lesson.id, { played: played.current, ...input });
      if (result.accepted && input.move) {
        const game = line.current ??= new Chess(lesson.fen);
        game.move(input.move);
        if (result.reply) game.move(result.reply);
        played.current = result.reply ? [...played.current, input.move, result.reply] : [...played.current, input.move];
        setPgn(game.pgn());
      }
      setPosition(previous => {
        const hints = result.hints.length > 0 ? result.hints : previous.hints;
        // A hint request changes only the hints: the position and the last move's comment stay.
        return input.hint ? { ...previous, hints } : { ...result, hints };
      });
      if (input.hint) setMarks(revealedHintMarks(position.fen, result.hints.map(text => ({ text }))));
      if (input.move && result.accepted) setMarks(undefined);
      if (input.move) setMessage(result.accepted ? result.complete ? 'Lesson complete.' : 'Correct. Keep going.' : 'That is not one of the lesson’s accepted moves. Try again.');
    } catch (error) { setMessage(errorNotice(error, 'check the move')); }
    finally { locked.current = false; setBusy(false); }
  }
  return <div ref={anchor} data-board-anchor tabIndex={-1}><Panel aria-labelledby={headingId}>
    {lesson.chapter_title && <p className="meta">{lesson.chapter_title}</p>}
    <h2 id={headingId} ref={heading} tabIndex={-1}>{lesson.title}</h2>
    <p className="meta">{lesson.builtin ? BUILTIN_PATH_LABEL : <>{lesson.pack_title} · By {lesson.author}</>}</p>
    <p className="meta">Checked by an engine.</p>
    <BoardWithPanel panelLabel="Study content" board={
      <CoachBoard browseLine fen={position.fen} pgn={pgn} visualizations={marks} orientation={lesson.fen.split(' ')[1] === 'b' ? 'black' : 'white'}
        deferMoveToParent resetAfterAttempt disabled={busy || position.complete} onMove={move => check({ move })} />
    }>
    <p className="study-task">{lesson.objective}</p>
    <p role="status">{message}</p>
    {position.accepted && position.comment && <p className="pack-answer-comment">About your move: {position.comment}</p>}
    <Button disabled={busy || position.complete} onClick={() => { void check({ hint: true }); }}>Show hint</Button>
    {position.hints.length > 0 && <ul aria-label="Lesson hints">{position.hints.map((hint, index) => <li key={index}>{hint}</li>)}</ul>}
    {position.complete && position.explanation !== null && <section aria-label="Lesson explanation"><h3>Explanation</h3><p>{position.explanation}</p></section>}
    {position.complete && position.also_accepted.length > 0 && <section aria-label="Also accepted">
      <h3>Also accepted</h3>
      <ul>{position.also_accepted.map(other => <li key={`${other.ply}-${other.move}`}>Move {(other.ply + 1) / 2}: {other.san}{other.comment ? `. ${other.comment}` : ''}</li>)}</ul>
    </section>}
    <nav className="study-next" aria-label="Pages of this pack">
      {previous && <Button onClick={previous.open}>Previous: {previous.title}</Button>}
      {next && <Button variant="primary" onClick={next.open}>Next: {next.title}</Button>}
      <Button onClick={onClose}>{lesson.builtin ? 'Back to the unit' : 'Back to lesson packs'}</Button>
    </nav>
    </BoardWithPanel>
    <PackPageDetails pageId={lesson.id} concepts={lesson.concepts} prerequisites={lesson.prerequisites} licence={lesson.licence} linkTo={linkTo} />
  </Panel></div>;
}
