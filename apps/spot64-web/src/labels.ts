// The one place that turns codes into words. Components call these instead of
// formatting codes themselves; the spot64-ui/no-code-words lint rule enforces it.

import type { GameMoveReviewRead, ReviewBand } from './api/types';

/** Earlier versions persisted a placeholder for players who gave no name. */
export function playerDisplayName(name: string | null | undefined): string | null {
  return name && name !== 'Anonymous' ? name : null;
}

type ReviewExact = NonNullable<GameMoveReviewRead['exact']>;

const exactOutcomeWords: Record<ReviewExact['before']['outcome'], string> = {
  win: 'winning',
  win_but_claimable_draw: 'winning, but drawn if the fifty-move rule is claimed',
  draw: 'drawn',
  loss_but_claimable_draw: 'losing, but drawn if the fifty-move rule is claimed',
  loss: 'losing',
};

/** The move note's line, such as "Exact: winning → drawn" or "Exact (online): still winning". */
export function exactResultWords(exact: ReviewExact): string {
  const { before, after } = exact;
  const label = exact.source === 'online' ? 'Exact (online)' : 'Exact';
  return before.outcome === after.outcome
    ? `${label}: still ${exactOutcomeWords[after.outcome]}`
    : `${label}: ${exactOutcomeWords[before.outcome]} → ${exactOutcomeWords[after.outcome]}`;
}

export function exactReviewDisagreement(exact: ReviewExact, band: GameMoveReviewRead['band']): string | null {
  if (exact.verdict === 'kept' && (band === 'mistake' || band === 'blunder')) {
    return `The endgame tables show this move kept the result; the engine's estimate rated it a ${band === 'mistake' ? 'mistake' : 'blunder'}.`;
  }
  if (band !== 'sound' && band !== 'inaccuracy') return null;
  const change = exact.verdict === 'win_to_draw'
    ? exact.after.outcome === 'win_but_claimable_draw'
      ? 'let the defender claim a draw under the fifty-move rule'
      : 'gave away the win'
    : exact.verdict === 'draw_to_loss' ? 'gave away the draw'
      : exact.verdict === 'win_to_loss' ? 'turned a win into a loss'
        : null;
  return change ? `The endgame tables show this move ${change}; the engine's estimate rated it ${band === 'sound' ? 'sound' : 'only an inaccuracy'}.` : null;
}

export function numberedMove(fen: string, san: string, offset = 0): string {
  const fields = fen.split(' ');
  const halfMove = offset + (fields[1] === 'b' ? 1 : 0);
  return `${Number(fields[5]) + Math.floor(halfMove / 2)}${halfMove % 2 ? '...' : '.'} ${san}`;
}

const GRADES = { inaccuracy: 'Inaccuracy', mistake: 'Mistake', blunder: 'Blunder' } as const;

export function reviewGrade(band: ReviewBand | null | undefined) {
  return band === 'inaccuracy' || band === 'mistake' || band === 'blunder' ? GRADES[band] : undefined;
}

/** The task of a retry: the move to beat, and what the lesson asks of a better one ("one that does not allow checkmate"). */
export function betterMoveTask(move: string, instruction: string): string {
  const condition = lessonCondition(instruction);
  return `Find a better move than ${move}${condition ? `: one that ${condition}` : ''}`;
}

/** What a lesson asks of the move ("does not allow checkmate"), or nothing beyond a good one. */
export function lessonCondition(instruction: string): string | undefined {
  return / that (.+?)\.?$/.exec(instruction)?.[1].replace(/\bmate\b/, 'checkmate');
}

export const FOUNDATIONS_TITLE = 'Foundations';
export const FOUNDATIONS_DESCRIPTION = 'Learn basic chess ideas and test what you know';
export const BUILTIN_PATH_LABEL = 'Spot64 foundations path';

export const foundationsUnitState = {
  checking: 'Checking positions',
  unavailable: 'Checkpoint unavailable',
  ready: 'Ready to start',
  in_progress: 'In progress',
  waiting: 'Waiting for a retry',
  passed: 'Passed',
  used_up: 'No unseen positions left',
} as const;

export function foundationsCheckState(state: string): string {
  switch (state) {
    case 'pending':
    case 'verifying': return 'Checking positions…';
    case 'verified': return 'Positions checked';
    case 'partial': return 'Some positions could not be checked';
    default: return 'Could not check the path';
  }
}

/** A code as lowercase words for use mid-sentence: `insufficient_material` → `insufficient material`. */
export function codeWords(code: string): string {
  return code.replace(/[_-]+/g, ' ').trim();
}

/** Names that keep their own case, even at the start of a label. */
export const PROPER_NAMES: readonly string[] = ['mpchess'];

/** Text with its first letter capitalised, as every label and heading starts, unless it starts with a proper name. */
export function sentenceCase(text: string): string {
  if (PROPER_NAMES.some(name => text === name || text.startsWith(`${name} `))) return text;
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** A code as a label that has no curated name: `owned_saved_games` → `Owned saved games`. */
export function codeLabel(code: string): string {
  return sentenceCase(codeWords(code));
}

/**
 * A skill code's name from the `skill_names` its response carries.
 * The server names every code it sends, so a missing name is a contract bug.
 */
export function skillLabel(code: string, names: Readonly<Record<string, string>>): string {
  const name = names[code];
  if (name === undefined) throw new Error(`The response names no skill "${code}".`);
  return name;
}
