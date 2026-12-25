import { useEffect, useId, useMemo, useRef, useState, type Ref, type RefObject } from 'react';
import { flushSync } from 'react-dom';
import { Chess } from 'chess.js';
import type { LessonExplanationRead, LessonSpec, SentenceEvidence, Visualization } from '../api/types';
import { numberedMove } from '../labels';
import { claimLinePlayback, releaseLinePlayback } from './activeLinePlayback';
import { Icon } from './Icon';
import { LessonTrustLabel } from './LessonTrustLabel';
import { prefersReducedMotion } from './LinePlayback';
import { resolveMove } from './moveEntry';
import { Button, Dialog } from './Primitives';
import { lessonMarks, playbackFrames } from './playbackFrames';
import { mistakeName, ProvisionalRule } from './provisional';
import { useLineKeys } from './useLineKeys';
import './Mistake.css';

const firstSentence = new Intl.Segmenter('en', { granularity: 'sentence' });
const emptyEvidence: SentenceEvidence[] = [];
const displaySentence = (text: string) => firstSentence.segment(text)[Symbol.iterator]().next().value?.segment.trim() ?? '';
const includesMoves = (prefix: string[], moves: string[]) => prefix.length === moves.length && prefix.every((move, index) => move === moves[index]);

interface Proof {
  sentence: SentenceEvidence;
  frames: ReturnType<typeof playbackFrames>;
  marks?: Visualization[];
}

/** The board stays with its screen, so a review, a retry and its proof can share one position widget. */
export function useMistake(lesson?: LessonSpec, played?: string, evidence?: LessonExplanationRead, onShow?: () => void,
  sharedFrame?: RefObject<HTMLDivElement | null>) {
  const id = useId();
  const ownFrame = useRef<HTMLDivElement>(null);
  const frameRef = sharedFrame ?? ownFrame;
  const fen = lesson?.source.fen;
  const accepted = lesson?.interaction.accepted_moves;
  const sentences = evidence?.explanation_sentences ?? emptyEvidence;
  const reported = lesson?.explanation;
  const comparison = useMemo(() => {
    if (!fen) return null;
    const game = new Chess(fen);
    const resolve = (move: string | undefined) => move ? resolveMove(game, move) : null;
    const yourMove = resolve(played);
    const better = accepted?.[0];
    const betterMove = resolve(better?.lan ?? better?.san);
    const marks: Visualization[] = [];
    if (yourMove?.kind === 'move') marks.push({
      command: 'draw_arrow', intent: 'played', origin: yourMove.move.from, target: yourMove.move.to,
      description: `You played ${yourMove.move.san}`,
    });
    if (betterMove?.kind === 'move') marks.push({
      command: 'draw_arrow', intent: 'better', origin: betterMove.move.from, target: betterMove.move.to,
      description: `Better move: ${betterMove.move.san}`,
    });
    return {
      marks,
      played: yourMove?.kind === 'move' ? numberedMove(fen, yourMove.move.san) : undefined,
      better: betterMove?.kind === 'move' ? numberedMove(fen, betterMove.move.san) : undefined,
    };
  }, [fen, played, accepted]);
  const proofs = useMemo(() => {
    const result: Proof[] = [];
    if (!fen) return result;
    for (const sentence of sentences) {
      for (const item of [sentence, ...sentence.premises]) {
        if (!item.origin_fen || (item.kind !== 'line' && item.kind !== 'fact')) continue;
        if (result.some(({ sentence: prior }) => prior.text === item.text && prior.origin_fen === item.origin_fen &&
          includesMoves(prior.moves, item.moves) && includesMoves(prior.squares, item.squares))) continue;
        const frames = playbackFrames(item.origin_fen, item.moves, item.text, true);
        if (item.kind === 'line' && frames.length < 2) continue;
        result.push({ sentence: item, frames, marks: item.kind === 'fact' ? item.squares.map(square =>
          ({ command: 'highlight_square', square, description: item.detail ?? item.text })) : undefined });
      }
    }
    return result;
  }, [fen, sentences]);
  const defaultLine = proofs.find(proof => proof.frames.length > 1);
  const [view, setView] = useState<{ proof: Proof; index: number; playing: boolean } | null>(null);
  const active = view && proofs.includes(view.proof) ? view : null;
  const frame = active?.proof.frames[active.index];
  const stop = () => { releaseLinePlayback(id); setView(null); };
  const show = (proof: Proof, index: number, playing: boolean) => {
    claimLinePlayback(id, () => setView(null));
    onShow?.();
    setView({ proof, index, playing });
  };
  const lastStep = active ? active.proof.frames.length - 1 : 0;
  const goTo = (index: number) => {
    if (active && index >= 0 && index <= lastStep) setView({ proof: active.proof, index, playing: false });
  };
  useLineKeys(lastStep || null, active?.index ?? 0, goTo, lastStep > 0, frameRef);
  useEffect(() => () => releaseLinePlayback(id), [id, proofs]);

  useEffect(() => {
    if (!active?.playing) return;
    const timer = window.setTimeout(() => setView(current => {
      if (current !== active) return current;
      const index = current.index + 1;
      return { ...current, index, playing: index < current.proof.frames.length - 1 };
    }), 900);
    return () => window.clearTimeout(timer);
  }, [active]);

  // An opener such as "Take a closer look." is no reason.
  const reason = sentences.find(sentence => sentence.kind !== 'advice') ?? sentences[0];
  const primary = displaySentence(reason?.text ?? reported?.text ?? accepted?.[0]?.reason ?? '');
  const matching = active && frame && proofs.find(proof => proof.sentence.origin_fen === active.proof.sentence.origin_fen &&
    includesMoves(proof.sentence.moves, frame.moves));
  const sentence = active?.proof.sentence.kind === 'fact' ? displaySentence(active.proof.sentence.text)
    : frame?.uci ? displaySentence(matching ? matching.sentence.text : '') : primary;
  return {
    comparison, defaultLine, proofs, active, sentence, primary, stop,
    sentences, writtenByLocalModel: evidence?.explanation_outcome?.kind === 'accepted',
    play() {
      if (active?.playing) return setView({ ...active, playing: false });
      const proof = active && active.proof.frames.length > 1 ? active.proof : defaultLine;
      if (!proof) return;
      const index = active?.proof === proof && active.index < proof.frames.length - 1 ? active.index + 1 : 1;
      show(proof, index, index < proof.frames.length - 1 && !prefersReducedMotion());
    },
    showProof: (proof: Proof) => show(proof, 0, false),
    step: (direction: -1 | 1) => active && goTo(active.index + direction),
    board: lesson ? {
      frameRef, fen: frame?.fen ?? lesson.source.fen, preview: frame !== undefined, lastMove: frame?.uci,
      visualizations: frame ? active?.proof.marks ?? frame.marks : comparison?.marks.length ? comparison.marks : lessonMarks(lesson),
    } : null,
  };
}

interface MistakeProps {
  lesson: LessonSpec;
  /** The kind of mistake, for a screen that doesn't name it elsewhere. */
  name?: string;
  view: ReturnType<typeof useMistake>;
  provisional?: boolean;
  answerRef?: Ref<HTMLDivElement>;
  testId?: string;
  onCompare?: () => void;
}

export function Mistake({ lesson, name, view, provisional, answerRef, testId = 'mistake', onCompare }: MistakeProps) {
  const proofLabel = useId();
  const [dialog, setDialog] = useState(false);
  const play = useRef<HTMLButtonElement>(null);
  const evidenceButton = useRef<HTMLButtonElement>(null);
  const { active, comparison, sentence, primary, defaultLine, proofs, sentences, writtenByLocalModel } = view;
  const showSource = writtenByLocalModel && !!sentence;
  const closeDialog = () => {
    // Focus can only return once the dialog no longer covers the page.
    flushSync(() => setDialog(false));
    evidenceButton.current?.focus({ preventScroll: true });
  };
  const accepted = lesson.interaction.accepted_moves;
  const move = active?.proof.frames[active.index]?.san;
  return <div className="mistake" data-mistake data-testid={testId} ref={answerRef} tabIndex={answerRef ? -1 : undefined}>
    {(comparison?.played || comparison?.better) && <div className="mistake__moves">
      {comparison.played && <span data-move="played"><i className="mistake__number">1</i> You played <strong>{comparison.played}</strong>{provisional ? ' (provisional)' : ''}</span>}
      {comparison.better && <span data-move="better"><i className="mistake__number">{comparison.played ? 2 : 1}</i> Better move: <strong>{comparison.better}</strong></span>}
    </div>}
    {(sentence || move) && <p className="mistake__sentence" role="status">{move && <strong>{move}{sentence ? ' · ' : ''}</strong>}{sentence}</p>}
    <div className="mistake__credit">
      {showSource && <p className="meta">Written by your local model</p>}
      <LessonTrustLabel verification={lesson.verification} />
    </div>
    <div className="mistake__controls">
      {onCompare && <Button onClick={onCompare}>Compare moves</Button>}
      {defaultLine && <Button ref={play} onClick={view.play}>{active?.playing ? 'Pause' : 'Play the line'}</Button>}
      {(primary || name || proofs.length > 0 || accepted.length > 1 || provisional) && <Button ref={evidenceButton} onClick={() => setDialog(true)}>See why</Button>}
      {active && <>
        {active.proof.frames.length > 1 && <>
          <Button iconOnly aria-label="Previous move" title="Previous move" disabled={active.index === 0} onClick={() => view.step(-1)}><Icon name="Previous" /></Button>
          <Button iconOnly aria-label="Next move" title="Next move" disabled={active.index === active.proof.frames.length - 1} onClick={() => view.step(1)}><Icon name="Next" /></Button>
        </>}
        <Button onClick={() => { view.stop(); (play.current ?? evidenceButton.current)?.focus(); }}>Return to position</Button>
      </>}
    </div>
    {dialog && <Dialog open title="Why this move?" onClose={closeDialog}>
      {name && <p><strong>{mistakeName(name, !!provisional)}</strong></p>}
      {proofs.length ? <ul className="mistake__proofs">{proofs.map((proof, index) => <li key={index}>
        <p id={`${proofLabel}-${index}`}>{proof.sentence.text}</p>
        {proof.sentence.detail && proof.sentence.detail !== proof.sentence.text && <p>{proof.sentence.detail}</p>}
        <Button aria-describedby={`${proofLabel}-${index}`} onClick={() => { view.showProof(proof); closeDialog(); }}>Show on the board</Button>
      </li>)}</ul> : lesson.explanation?.text && <p>{lesson.explanation.text}</p>}
      {proofs.length > 0 && sentences.filter(item => !proofs.some(proof => proof.sentence.text === item.text))
        .map((item, index) => <p key={index}>{item.text}</p>)}
      {proofs.length === 0 && lesson.source.kind === 'player_game' && <p>No checked example is available.</p>}
      {accepted.length > 1 && <p>Other better moves: {accepted.slice(1).map(move => numberedMove(lesson.source.fen, move.san)).join(', ')}</p>}
      {provisional && <ProvisionalRule />}
    </Dialog>}
  </div>;
}
