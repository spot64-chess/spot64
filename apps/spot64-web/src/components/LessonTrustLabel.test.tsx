import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { LessonTrustLabel } from './LessonTrustLabel';
import type { Verification } from '../api/types';

afterEach(cleanup);

describe('LessonTrustLabel', () => {
  it.each([
    ['verified', null],
    ['source_verified', 'You can replay this line, but the answers are not checked.'],
    ['unverified', 'The answers are not checked.'],
  ] as const)('shows the %s trust label', (status, words) => {
    const engineChecked = status === 'verified';
    render(<LessonTrustLabel verification={{ status, engine: engineChecked ? 'stockfish' : null,
      engine_binary_digest: engineChecked ? 'digest' : null, nodes: engineChecked ? 10000 : null,
      multipv: engineChecked ? 8 : null, verified_at: status === 'unverified' ? null : '2026-11-12T00:00:00Z' }} />);
    if (words === null) expect(screen.queryByTestId('lesson-trust')).not.toBeInTheDocument();
    else expect(screen.getByTestId('lesson-trust')).toHaveTextContent(words);
  });

  it('never shows a stronger label than unverified for a status it does not know', () => {
    render(<LessonTrustLabel verification={{ status: 'engine_approved' } as unknown as Verification} />);
    expect(screen.getByTestId('lesson-trust')).toHaveTextContent('The answers are not checked.');
  });
});
