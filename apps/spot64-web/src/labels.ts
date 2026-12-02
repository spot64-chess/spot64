// The one place that turns codes into words. Components call these instead of
// formatting codes themselves; the spot64-ui/no-code-words lint rule enforces it.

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
