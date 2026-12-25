import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { PatternsReport } from '../api/types';
import { MistakeCounts } from './MistakeCounts';
import { PatternCard } from './PatternCard';
import { RecurrenceReportBody } from './PatternRecurrencePanel';
import { recurrenceFixture } from './PatternRecurrencePanel.test';

const code = 'threat_processing.missed_capture';
const patterns: PatternsReport = {
  player_id: 'owner', eligible_game_count: 5, recent_game_count: 5, minimum_occurrences: 3, status: 'recurring_diagnosis', study_units: {}, skill_moves: {},
  provisional: [code],
  recent_mistakes: [{ concept: code, name: 'Missed capture', games: 4 }, { concept: 'threat_processing.missed_check', name: 'Missed check', games: 2 }],
  recurring_diagnoses: [{ diagnosis: code, name: 'Missed capture', template: 'A capture was missed.', occurrence_count: 3, game_ids: ['one', 'two', 'three'],
    evidence_references: [], observed_loss: null, scored_occurrences: 0, total_occurrences: 4, practice_themes: [], supporting_moves: [] }],
};
const note = /hasn’t passed Spot64’s accuracy check/;

describe('provisional diagnoses', () => {
  it('marks only the types without a passing result, and says what the mark means', () => {
    render(<MistakeCounts report={patterns} />);
    expect(screen.getByRole('rowheader', { name: 'Missed capture (provisional)' })).toBeVisible();
    expect(screen.getByRole('rowheader', { name: 'Missed check' })).toBeVisible();
    expect(screen.getByText(note).closest('details')).not.toHaveAttribute('open');
    expect(screen.getByText('What provisional means')).toBeVisible();
  });

  it.each([[[code], 'Missed capture (provisional)', 1], [[], 'Missed capture', 0]])('titles a recurring pattern with %j provisional', (provisional, title, notes) => {
    render(<PatternCard report={{ ...patterns, provisional }} />);
    expect(screen.getByRole('heading', { level: 3 })).toHaveTextContent(title);
    expect(screen.queryAllByText(note)).toHaveLength(notes);
    // The label changes nothing else: the pattern can still be practised.
    expect(screen.getByRole('button', { name: 'Practise this pattern' })).toBeEnabled();
  });

  it('marks a before-and-after comparison', () => {
    render(<RecurrenceReportBody report={{ ...recurrenceFixture, patterns: recurrenceFixture.patterns.map(pattern => ({ ...pattern, provisional: true })) }} />);
    expect(screen.getByRole('heading', { level: 3 })).toHaveTextContent('Missed capture (provisional)');
    expect(screen.getByText(note).closest('details')).not.toHaveAttribute('open');
    expect(screen.getByText('What provisional means')).toBeVisible();
  });
});
