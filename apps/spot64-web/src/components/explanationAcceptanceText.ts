import type { ExplanationFallback, ModelAcceptance } from '../api/types';

const FALLBACK_TEXT: Record<ExplanationFallback, string> = {
  rejected: 'failed a check',
  timeout: 'took too long',
  provider_error: 'could not reach the model',
  invalid_evidence: 'had engine evidence Spot64 could not use',
};
const FALLBACK_ORDER: ExplanationFallback[] = ['rejected', 'timeout', 'provider_error', 'invalid_evidence'];

const percent = (value: number) => `${Math.round(value * 100)}%`;

/** How often one model's wording passed the checks, from the player's saved lessons. */
export function acceptanceText(entry: ModelAcceptance): string {
  if (entry.tried === 0) return `${entry.model} has no recorded lesson explanations yet.`;
  const counts = `${entry.model} worded ${entry.passed} of the ${entry.tried} lesson ${entry.tried === 1 ? 'explanation' : 'explanations'} it tried`;
  if (entry.rate === null || entry.low === null || entry.high === null) return `${counts}. Not enough explanations yet to estimate a rate.`;
  return `${counts} (${percent(entry.rate)}, likely between ${percent(entry.low)} and ${percent(entry.high)}).`;
}

/** Why the rest of that model's lessons used the built-in wording, or an empty string. */
export function fallbackText(entry: ModelAcceptance): string {
  const parts = FALLBACK_ORDER.flatMap(kind => entry.fallbacks[kind] ? [`${entry.fallbacks[kind]} ${FALLBACK_TEXT[kind]}`] : []);
  return parts.length ? `The rest used the built-in wording: ${parts.join(', ')}.` : '';
}

/** Lessons too long to send to that model, which are not counted as tried, or an empty string. */
export function tooLargeText(entry: ModelAcceptance): string {
  const count = entry.too_large;
  if (count === 0) return '';
  return `${count} ${count === 1 ? 'lesson was' : 'lessons were'} too long to send to it and used the built-in wording.`;
}
