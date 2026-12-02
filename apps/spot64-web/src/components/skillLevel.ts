/** Words for an estimated skill mastery between 0 and 1. */
export function skillLevel(mastery: number): 'Needs work' | 'Improving' | 'Solid' {
  if (mastery < 0.4) return 'Needs work';
  if (mastery < 0.7) return 'Improving';
  return 'Solid';
}
