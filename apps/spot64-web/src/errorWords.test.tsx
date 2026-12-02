import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { ApiRequestError, BotPlayUnavailableError, requestFailure } from './api/client';
import { NetworkError } from './api/networkError';
import { errorWords, startupFailure, technicalText } from './errorWords';
import { ErrorNotice } from './components/ErrorNotice';

afterEach(cleanup);

describe('player error wording', () => {
  it('uses the HTTP action and status rather than the server message', () => {
    expect(errorWords(new ApiRequestError('Traceback', 500, null, 'load the game'))).toBe("Couldn't load the game. Try again in a moment.");
    expect(errorWords(new ApiRequestError('Not found', 404), 'load your games')).toBe("Couldn't load your games. It may no longer be available. Go back and check again.");
    expect(errorWords(new TypeError('Cannot read properties of undefined'), 'load your skills')).toBe("Couldn't load your skills. Try again.");
    expect(errorWords(new NetworkError(new TypeError('Failed to fetch'), false), 'load the famous games')).toBe("Couldn't load the famous games. Check your connection and try again.");
    expect(errorWords(new NetworkError(new TypeError('Failed to fetch'), true), 'load the game')).toBe("Couldn't load the game. Try again; if it keeps happening, restart Spot64.");
  });

  it.each([
    ['duplicate_game', 'Open the copy already in your games.'],
    ['engine_capability_unavailable', 'Choose an engine profile that supports this feature.'],
    ['lesson_attempt_limit_reached', 'Review the lesson or choose another one.'],
    ['variant_not_covered', 'Choose a game with standard chess rules.'],
  ])('preserves specific advice for %s even when a generic status applies', (code, advice) => {
    expect(errorWords(new ApiRequestError('internal detail', 503, code), 'open this game')).toContain(advice);
  });

  it('keeps bot ladder recovery actionable', () => {
    expect(errorWords(new BotPlayUnavailableError('internal reason', 'policy_mismatch'))).toContain('Start a new game');
  });

  it('retains HTTP status, action, server code and technical information', async () => {
    const response = new Response(JSON.stringify({ detail: { code: 'variant_not_covered', message: 'Technical response' } }), { status: 422 });
    const error = await requestFailure(response, 'open the game');
    expect(error).toMatchObject({ status: 422, code: 'variant_not_covered', action: 'open the game' });
    expect(technicalText(error)).toContain('Technical response');
  });

  it('keeps technical text hidden until Details is expanded', () => {
    render(<ErrorNotice error={new ApiRequestError('Original error detail', 500)} action="load your progress" />);
    expect(screen.getByText(/Couldn't load your progress/)).toBeVisible();
    expect(screen.getByText('Original error detail')).not.toBeVisible();
    const disclosure = screen.getByRole('button', { name: 'Details' });
    fireEvent.click(disclosure);
    expect(disclosure).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Original error detail')).toBeVisible();
  });

  it('preserves typed startup IPC messages', () => {
    const data = { kind: 'database', message: 'Database error', logPath: '/tmp/server.log' };
    expect(startupFailure(data)).toEqual(data);
  });

  it.each(['raw IPC rejection', { kind: 'disk_full', message: 'raw IPC rejection', logPath: '/tmp/server.log' }])('does not infer a launch cause from unknown startup data', failure => {
    expect(startupFailure(failure)).toMatchObject({ kind: 'unknown', message: 'raw IPC rejection' });
  });

  it('keeps an unknown IPC object without a message readable in technical details', () => {
    expect(startupFailure({ kind: 'disk_full' })).toEqual({ kind: 'unknown', message: '{"kind":"disk_full"}', logPath: '' });
  });
});
