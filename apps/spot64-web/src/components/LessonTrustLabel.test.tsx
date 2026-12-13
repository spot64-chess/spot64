import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { LessonTrustLabel } from './LessonTrustLabel';
import type { Verification } from '../api/types';

afterEach(cleanup);

describe('LessonTrustLabel', () => {
  it.each([
    ['verified', 'Checked by an engine.'],
    ['source_verified', 'Line from the source. Only its legality is checked; no engine judged it.'],
    ['unverified', 'Not checked. These answers are not verified.'],
  ] as const)('shows the %s trust label', (status, words) => {
    const engineChecked = status === 'verified';
    render(<LessonTrustLabel verification={{ status, engine: engineChecked ? 'stockfish' : null,
      engine_binary_digest: engineChecked ? 'digest' : null, nodes: engineChecked ? 10000 : null,
      multipv: engineChecked ? 8 : null, verified_at: status === 'unverified' ? null : '2026-11-12T00:00:00Z' }} />);
    expect(screen.getByTestId('lesson-trust')).toHaveTextContent(words);
    expect(screen.getByTestId('lesson-trust')).toHaveAttribute('data-status', status);
  });

  it('never shows a stronger label than unverified for a status it does not know', () => {
    render(<LessonTrustLabel verification={{ status: 'engine_approved' } as unknown as Verification} />);
    expect(screen.getByTestId('lesson-trust')).toHaveTextContent('Not checked. These answers are not verified.');
  });
});
