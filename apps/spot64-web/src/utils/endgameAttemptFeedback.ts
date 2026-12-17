import type { LessonAttemptRead } from '../api/types';

export function endgameAttemptFeedback(attempt: LessonAttemptRead): string {
  if (attempt.judged_by !== 'exact') return '';
  return attempt.success
    ? ' The endgame tables show this keeps the best result.'
    : ' The endgame tables show another move keeps a better result.';
}
