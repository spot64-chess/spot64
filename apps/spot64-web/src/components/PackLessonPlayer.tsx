import type { ReactNode } from 'react';
import { errorNotice } from './ErrorNotice';
import { useEffect, useId, useRef, useState } from 'react';
import { LessonPacksApi } from '../api/lessonPacks';
import type { LessonRead, PackCheckCreate, PackCheckRead } from '../api/types';
import { CoachBoard } from './CoachBoard';
import { Button, Panel } from './Primitives';
import './Study.css';

export function PackLessonPlayer({ lesson, onClose }: { lesson: LessonRead; onClose: () => void }) {
  const [position, setPosition] = useState<PackCheckRead>({ accepted: false, fen: lesson.fen, ply: 0, reply: null, complete: false, hints: [], explanation: null, answer: null, comment: null, also_accepted: [] });
  // The moves played so far: the server walks the lesson from its start on every check.
  const played = useRef<string[]>([]);
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  const [message, setMessage] = useState<ReactNode>('');
  const headingId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, []);
  async function check(input: Omit<PackCheckCreate, 'played'>) {
    if (locked.current || position.complete) return;
    locked.current = true;
    setBusy(true);
    setMessage('');
    try {
      const result = await LessonPacksApi.check(lesson.pack_id, lesson.id, { played: played.current, ...input });
      if (result.accepted && input.move) played.current = [...played.current, input.move, ...(result.reply ? [result.reply] : [])];
      setPosition(previous => ({ ...result, hints: result.hints.length > 0 ? result.hints : previous.hints }));
      if (input.move) setMessage(result.accepted ? result.complete ? 'Lesson complete.' : 'Correct. Keep going.' : 'That is not the lesson’s move. Try again.');
    } catch (error) { setMessage(errorNotice(error, 'check the move')); }
    finally { locked.current = false; setBusy(false); }
  }
  return <Panel aria-labelledby={headingId}>
    <h2 id={headingId} ref={heading} tabIndex={-1}>{lesson.title}</h2>
    <p className="meta">Community pack: {lesson.pack_title} · Author: {lesson.author}</p>
    <p className="meta">This lesson is not from your games. It is practice only: it does not change your progress or skills.</p>
    <div className="board-workspace">
    <div className="board-workspace__board">
    <CoachBoard fen={position.fen} orientation={lesson.fen.split(' ')[1] === 'b' ? 'black' : 'white'}
      deferMoveToParent resetAfterAttempt disabled={busy || position.complete} onMove={move => check({ move })} />
    </div>
    <div className="board-workspace__side working-controls">
    <p className="eyebrow">Your task</p>
    <p className="study-task">{lesson.objective}</p>
    <p role="status">{message}</p>
    <Button disabled={busy || position.complete} onClick={() => { void check({ hint: true }); }}>Show hint</Button>
    {position.hints.length > 0 && <ul aria-label="Lesson hints">{position.hints.map((hint, index) => <li key={index}>{hint}</li>)}</ul>}
    {position.complete && position.explanation !== null && <section aria-label="Lesson explanation"><h3>Explanation</h3><p>{position.explanation}</p></section>}
    {lesson.themes.length > 0 && <p>Themes: {lesson.themes.join(', ')}</p>}
    <div className="study-next"><Button onClick={onClose}>Back to lesson packs</Button></div>
    </div>
    </div>
  </Panel>;
}
