export type StartupFailureKind = 'could_not_launch' | 'port_in_use' | 'timed_out' | 'stopped' | 'database';
export interface StartupFailure {
  kind: StartupFailureKind;
  message: string;
  logPath: string;
}

export const startupWords: Record<StartupFailureKind, { sentence: string; suggestion: string }> = {
  could_not_launch: { sentence: 'Spot64 could not open a file it needs to start.', suggestion: 'Check that your security software has not blocked Spot64, or reinstall the app.' },
  port_in_use: { sentence: 'Another program is using the port Spot64 needs.', suggestion: 'Close it or restart your computer.' },
  timed_out: { sentence: 'Spot64 did not finish starting within 30 seconds.', suggestion: 'Close other programs and try again.' },
  stopped: { sentence: 'Part of Spot64 stopped before it was ready.', suggestion: 'Restart your computer and try again.' },
  database: { sentence: 'Spot64 could not open or upgrade your saved games and progress.', suggestion: 'Check that you have free disk space and that Spot64 can access its data folder.' },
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
      ? error.kind as StartupFailureKind : 'could_not_launch';
    const logPath = 'logPath' in error && typeof error.logPath === 'string' ? error.logPath : '';
    return { kind, message: technicalText(error), logPath };
  }
  return { kind: 'could_not_launch', message: technicalText(error), logPath: '' };
}

export function startupDetails(failure: StartupFailure): string {
  return `${failure.message}\n${failure.logPath ? `Log file: ${failure.logPath}` : 'Log location unavailable'}`;
}

const codeAdvice: Record<string, string> = {
  duplicate_game: 'Open the copy already in your games.',
  engine_capability_unavailable: 'Choose an engine profile that supports this feature.',
  lesson_attempt_limit_reached: 'Review the lesson or choose another one.',
  variant_not_covered: 'Choose a game with standard chess rules.',
  bot_play_unavailable: 'Switch to the Stockfish engine profile to play a bot.',
};

export function errorWords(error: unknown, action?: string): string {
  const request = error instanceof Error && 'status' in error && typeof error.status === 'number' ? error : null;
  const code = request && 'code' in request && typeof request.code === 'string' ? request.code : null;
  const requestAction = request && 'action' in request && typeof request.action === 'string' ? request.action : null;
  const prefix = `Couldn't ${action ?? requestAction ?? 'complete this action'}.`;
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
  } else if (request && typeof request.status === 'number' && request.status >= 500) {
    advice = 'Try again in a moment.';
  } else if (error instanceof TypeError || request?.status === 0 || (typeof navigator !== 'undefined' && !navigator.onLine)) {
    advice = 'Check your connection and try again.';
  } else {
    advice = 'Try again.';
  }
  return `${prefix} ${advice}`;
}
