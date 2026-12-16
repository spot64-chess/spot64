// The one place that turns codes into words. Components call these instead of
// formatting codes themselves; the spot64-ui/no-code-words lint rule enforces it.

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
