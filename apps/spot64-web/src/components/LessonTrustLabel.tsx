import type { Verification } from '../api/types';

// LessonSpec 1.0 section 6: the renderer shows the trust label from `verification.status`.
const WORDS = {
  verified: 'Checked by an engine.',
  source_verified: 'You can replay this line, but the answers are not checked.',
  unverified: 'The answers are not checked.',
} as const;

export function LessonTrustLabel({ verification }: { verification: Verification }) {
  // A status this client does not know gets the weakest label, never a stronger one.
  const status = verification.status in WORDS ? verification.status : 'unverified';
  return <p className="meta lesson-trust" data-testid="lesson-trust" data-status={status}>{WORDS[status]}</p>;
}
