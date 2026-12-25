import { describe, expect, it } from 'vitest';
import { Chess } from 'chess.js';
import { hintMarks, namedSquares, playbackFrames, revealedHintMarks } from './playbackFrames';

// White: king e1, queen d1, knight e5. Black: king e8, bishop b8.
const FEN = '1b2k3/8/8/4N3/8/8/8/3QK3 w - - 0 1';

describe('playbackFrames', () => {
  it('points at the knight and its new defender after Qd4', () => {
    const frames = playbackFrames(FEN, ['d1d4'], 'Qd4 defends the knight on e5.');
    expect(frames.map(frame => frame.step)).toEqual([0, 1]);
    expect(frames[0]).toMatchObject({ fen: FEN, moves: [], focus: [], marks: [{ command: 'draw_arrow', origin: 'd1', target: 'd4' }] });
    expect(frames[1].san).toBe('Qd4');
    expect(frames[1].focus).toEqual([{ from: 'd4', square: 'e5', relation: 'defends',
      sentence: 'The queen on d4 now defends the knight on e5.' }]);
    expect(frames[1].marks).toEqual([{ command: 'highlight_piece', squares: ['d4', 'e5'], pulse: true,
      description: 'The queen on d4 now defends the knight on e5.' }]);
  });

  it('names an attack on a piece of the other side', () => {
    const frames = playbackFrames('4k3/b7/8/4N3/8/8/8/3QK3 w - - 0 1', ['d1d4', 'a7b8'], 'Then Bb8 attacks the knight on e5.');
    expect(frames[2].focus.map(item => item.sentence)).toEqual(['The bishop on b8 now attacks the knight on e5.']);
  });

  it('marks only the played move when the explanation names no relation', () => {
    const frames = playbackFrames(FEN, ['d1d4'], 'The queen centralises.');
    expect(frames[1].focus).toEqual([]);
    expect(frames[1].marks[0]).toMatchObject({ command: 'highlight_square', squares: ['d1', 'd4'] });
  });

  it('skips a relation the piece already had from its origin', () => {
    // The queen on d4 defends e5 already; Qd5 still does, so it is not news.
    const frames = playbackFrames('1b2k3/8/8/4N3/3Q4/8/8/4K3 w - - 0 1', ['d4d5'], 'Qd5 defends the knight on e5.');
    expect(frames[1].focus).toEqual([]);
  });

  it('marks the move squares for a board without history, and accepts SAN', () => {
    const frames = playbackFrames(new Chess().fen(), ['e4', 'e7e5'], '', true);
    expect(frames[1].marks).toEqual([{ command: 'highlight_square', squares: ['e2', 'e4'], description: 'Example move e4.' }]);
    expect(frames[2].moves).toEqual(['e2e4', 'e7e5']);
  });

  it('ends the line at an illegal move and leaves the start position unchanged', () => {
    const frames = playbackFrames(FEN, ['d1d4', 'e1e8'], '');
    expect(frames).toHaveLength(2);
    expect(frames[0].fen).toBe(FEN);
    expect(playbackFrames('not a position', ['e2e4'])).toHaveLength(1);
  });
});

describe('hint marks', () => {
  it('draws an instruction to play a legal move, but does not label a move named in prose as best', () => {
    const opening = new Chess().fen();
    expect(hintMarks(opening, 'Play e4.')).toEqual([{ command: 'draw_arrow', origin: 'e2', target: 'e4', description: 'Play e4.' }]);
    expect(hintMarks(opening, 'Do not play e4.')).toEqual([{ command: 'highlight_square', squares: ['e4'], description: 'Do not play e4.' }]);
  });
});

describe('revealed hint marks', () => {
  it('keeps the marks of an earlier hint when the next one names no square', () => {
    const opening = new Chess().fen();
    const first = { text: 'Look at e4.' };
    const marks = [{ command: 'highlight_square' as const, squares: ['e4'], description: 'Look at e4.' }];
    expect(revealedHintMarks(opening, [first, { text: 'Use a pawn.' }])).toEqual(marks);
    expect(revealedHintMarks(opening, [first, { text: 'Play d4.' }])?.[0]).toMatchObject({ command: 'draw_arrow', origin: 'd2' });
    expect(revealedHintMarks(opening, [])).toBeUndefined();
  });
});

describe('namedSquares', () => {
  it('reads each square once', () => {
    expect(namedSquares('Qd4 defends e5; e5 is safe. Not h9 or e55.')).toEqual(['d4', 'e5']);
  });
});

describe('playbackFrames with a pin', () => {
  it('does not say that a pinned bishop defends', () => {
    // The rook on e8 pins Be2 to the king on e1, so the bishop cannot recapture on f3.
    const frames = playbackFrames('4r2k/8/8/8/8/5N2/8/4KB2 w - - 0 1', ['f1e2'], 'Be2 defends the knight on f3.');
    expect(frames[1].san).toBe('Be2');
    expect(frames[1].focus).toEqual([]);
    expect(frames[1].marks[0]).toMatchObject({ command: 'highlight_square', squares: ['f1', 'e2'] });
  });
});
