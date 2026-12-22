import type { MistakeMove, MistakeRate, MistakeRates, PlayerRecurrenceReport } from '../api/types';

export function mistakeMove(overrides: Partial<MistakeMove> = {}): MistakeMove {
  return { game_id: 'game-1', ply: 11, move_number: 6, colour: 'black', san: 'Nf1', opponent: 'arion_6', loss: 0.28,
    counted_on: '2026-11-13', dated_by: 'start', ...overrides };
}

export function mistakeRate(overrides: Partial<MistakeRate> = {}): MistakeRate {
  return { code: 'tactics.fork.knight', name: 'Knight fork', games: 20, moves: 800, occurrences: 8, per_100_moves: 1,
    interval_95_per_100: [0.43, 1.97], unreadable_games: 0, provisional: false, latest_moves: [mistakeMove()], ...overrides };
}

export function mistakeRates(overrides: Partial<MistakeRates> = {}): MistakeRates {
  return { minimum_games: 3, minimum_moves: 100, decay_days: 90, games: 20, moves: 800, dated_by: { start: 20 }, left_out: {},
    rates: [mistakeRate()], ...overrides };
}

export function recurrenceReport(overrides: Partial<PlayerRecurrenceReport> = {}): PlayerRecurrenceReport {
  return { player_id: 'profile-player', minimum_games_per_period: 3, minimum_owner_moves_per_game: 20, coverage: {},
    caveat: 'Descriptive association only.', patterns: [], mistake_rates: mistakeRates(), ...overrides };
}
