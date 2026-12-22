import type { ConceptResultsReport } from '../api/types';

export const conceptResultsFixture: ConceptResultsReport = {
  player_id: 'profile-player', minimum_results: 5, decay_days: 90,
  concepts: [{
    id: 'fork', area: 'Tactics', name: 'Fork', definition: 'One piece attacks two targets.',
    diagnoses: [
      { code: 'tactics.fork.knight', eligible: true, type: 'partial', note: 'Knight forks only.', shared_with: [] },
      { code: 'legacy.fork', eligible: false, type: 'exact', note: null, shared_with: [] },
    ],
    practice: [
      { source: 'lessons', type: 'partial', note: 'Knight forks only.', shared_with: [], counted: 4, solved: 2, share: null, interval_95: null },
      { source: 'puzzles', type: 'exact', note: null, shared_with: [], counted: 8, solved: 6, share: 0.75, interval_95: [0.45, 0.91] },
      { source: 'puzzles', type: 'one_to_many', note: null, shared_with: ['Double attack'], counted: null, solved: null, share: null, interval_95: null },
    ],
    credits: [{ type: 'partial', note: 'Forking checks only.', shared_with: [], count: 1, latest: [{ game_id: 'review-game', ply: 14, move_number: 7, colour: 'black', san: 'Nxd2+', opponent: 'Fixture White' }] }],
  }, {
    id: 'outpost', area: 'Piece placement', name: 'Outpost', definition: 'A square the opposing pawns cannot drive a piece from.',
    diagnoses: [], practice: [], credits: [],
  }],
};
