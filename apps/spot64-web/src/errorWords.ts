import type { EngineUnavailableError } from './api/client';
import { NetworkError } from './api/networkError';

export const analysisStopped = 'The analysis stopped before it finished.';

export type StartupFailureKind = 'could_not_launch' | 'port_in_use' | 'timed_out' | 'stopped' | 'database' | 'unknown';
export interface StartupFailure {
  kind: StartupFailureKind;
  message: string;
  logPath: string;
}

export const startupWords: Record<StartupFailureKind, { sentence: string; suggestion: string }> = {
  could_not_launch: { sentence: 'Spot64 could not open a file it needs to start.', suggestion: 'Check that your security software has not blocked Spot64, or reinstall the app.' },
  port_in_use: { sentence: 'Something else is stopping Spot64 from opening.', suggestion: 'Quit other copies of Spot64 and try again, or restart your computer.' },
  timed_out: { sentence: 'Spot64 did not finish starting within 30 seconds.', suggestion: 'Close other programs and try again.' },
  stopped: { sentence: 'Part of Spot64 stopped before it was ready.', suggestion: 'Restart your computer and try again.' },
  database: { sentence: 'Spot64 could not open your saved games and progress.', suggestion: 'Check that you have free space and that Spot64 can open the folder where your games are saved.' },
  unknown: { sentence: "Spot64 couldn't start.", suggestion: 'Try again; if it keeps happening, report the problem.' },
};

export function technicalText(error: unknown): string {
  if (error instanceof Error) {
    const detail = 'technicalDetail' in error && typeof error.technicalDetail === 'string' ? error.technicalDetail : '';
    return [error.message, detail, error.cause === undefined ? '' : technicalText(error.cause)].filter(Boolean).join('\n');
  }
  if (error !== null && typeof error === 'object' && 'message' in error && typeof error.message === 'string') return error.message;
  return typeof error === 'string' ? error : String(error);
}

export function startupFailure(error: unknown): StartupFailure {
  if (typeof error === 'object' && error !== null) {
    const kind = 'kind' in error && typeof error.kind === 'string' && Object.hasOwn(startupWords, error.kind)
      ? error.kind as StartupFailureKind : 'unknown';
    const logPath = 'logPath' in error && typeof error.logPath === 'string' ? error.logPath : '';
    let message = technicalText(error);
    if (!(error instanceof Error) && !('message' in error && typeof error.message === 'string')) {
      try { message = JSON.stringify(error) ?? message; }
      catch { /* A local rejection can be cyclic; retain its string representation. */ }
    }
    return { kind, message, logPath };
  }
  return { kind: 'unknown', message: technicalText(error), logPath: '' };
}

export function startupDetails(failure: StartupFailure): string {
  return `Start-up failure: ${failure.kind}\n${failure.message}\n${failure.logPath ? `Log file: ${failure.logPath}` : 'Log location unavailable'}`;
}

const codeAdvice: Record<string, string> = {
  archive_no_key: 'This copy of Spot64 cannot read that player record. Restore it in the copy that saved it.',
  archive_player_exists: 'This player is already in Spot64, so nothing was changed. To add training that is missing here, restore a training record.',
  archive_too_large: 'The file is larger than 256 MiB, the most Spot64 can restore. Nothing was changed.',
  archive_unreadable: 'The file is not a player archive this version of Spot64 can read, and nothing was changed. If a newer version saved it, update Spot64 and try again.',
  training_record_conflict: 'The file does not fit the games and lessons in this Spot64, so nothing was changed. Details say what is missing or different.',
  training_record_too_large: 'The file is larger than 64 MiB, the most Spot64 can restore. Nothing was changed.',
  training_record_unreadable: 'The file is not a training record of yours that this version of Spot64 can read, and nothing was changed. If a newer version saved it, update Spot64 and try again.',
  duplicate_game: 'Open the copy already in your games.',
  endgame_table_files: 'Check that Spot64 can save the tables, then try again.',
  endgame_table_space: 'Free some space and try again.',
  engine_capability_unavailable: 'Choose an engine profile that supports this feature.',
  exact_online_failed: 'The online endgame tables did not answer. Try again later.',
  exact_online_near_fifty_move_limit: 'The result depends on the fifty-move rule by a single move, so it is not shown.',
  exact_online_near_seventy_five_move_limit: 'The result depends on the seventy-five-move rule by a single move, so it is not shown.',
  exact_online_no_move: 'Reopen the review and choose the move again.',
  exact_online_not_covered: 'The online tables have no exact result for this move.',
  lesson_attempt_limit_reached: 'Review the lesson or choose another one.',
  variant_not_covered: 'Choose a game with standard chess rules.',
  bot_play_unavailable: 'Switch to the Stockfish engine profile to play a bot.',
};

/** A successfully read position whose meters must stay hidden until the hint is recorded. */
export class HealthHintRecordingError extends Error {
  constructor(cause: unknown) {
    super('The meters stay hidden because this position could not be counted as a hint.', { cause });
  }
}

export function errorWords(error: unknown, action?: string): string {
  if (error instanceof HealthHintRecordingError) {
    return `${error.message} ${recoveryAdvice(error.cause)}`;
  }
  const requestAction = error instanceof Error && 'action' in error && typeof error.action === 'string' ? error.action : null;
  return `Couldn't ${action ?? requestAction ?? 'complete this action'}. ${recoveryAdvice(error)}`;
}

function recoveryAdvice(error: unknown): string {
  const request = error instanceof Error && 'status' in error && typeof error.status === 'number' ? error : null;
  const code = request && 'code' in request && typeof request.code === 'string' ? request.code : null;
  if (request && typeof request.status === 'number' && request.status >= 500 && 'action' in request && request.action === 'check the checkpoint move') {
    // The server saves the move before any engine work, so it may be saved; the checkpoint reloads to show it.
    return 'Your move may already be saved. The checkpoint reloads to show it.';
  }
  if (error instanceof NetworkError) {
    return error.desktop ? 'Try again; if it keeps happening, restart Spot64.' : 'Check your connection and try again.';
  }
  if (code === 'engine_capability_unavailable') {
    const capability = (request as EngineUnavailableError).capability;
    if (capability?.kind === 'line_limit') {
      return `Your profile requests ${capability.requested} lines. This engine supports up to ${capability.maximum}. Choose a profile within that limit.`;
    }
    if (capability?.kind === 'unsupported_variant') {
      return 'Install an engine that plays this variant, such as Fairy-Stockfish, and select its profile.';
    }
  }
  let advice: string;
  if (code === 'bot_play_unavailable' && request && 'kind' in request) {
    advice = request.kind === 'policy_mismatch' ? 'Start a new game; this one uses a different bot ladder.'
      : request.kind === 'elo_out_of_range' ? 'Choose a supported bot strength in your engine profile.'
        : codeAdvice.bot_play_unavailable;
  } else if (code && Object.hasOwn(codeAdvice, code)) {
    advice = codeAdvice[code];
  } else if (request?.status === 404) {
    advice = 'It may no longer be available. Go back and check again.';
  } else if (request?.status === 409) {
    advice = 'run' in request ? 'Choose your next action.' : 'Refresh to get the latest information before trying again.';
  } else if (request?.status === 429) {
    advice = 'Too many requests were made. Wait a moment and try again.';
  } else if (request?.status === 400 || request?.status === 422) {
    advice = 'Check the information you entered and try again.';
  } else if (request?.status === 401 || request?.status === 403) {
    advice = 'Check that you are using the right player profile and try again.';
  } else if (request?.status === 504) {
    advice = 'The search took too long on this computer. Close other programs, then try again.';
  } else if (request && typeof request.status === 'number' && request.status >= 500) {
    advice = 'Try again in a moment.';
  } else if (request?.status === 0) {
    advice = 'Check your connection and try again.';
  } else {
    advice = 'Try again.';
  }
  return advice;
}
