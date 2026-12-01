/** Readable names for the Lichess puzzle theme keys, in the groups players browse them by. */
const GROUPS: [group: string, themes: Record<string, string>][] = [
  ['Tactics', {
    advancedPawn: 'Advanced pawn', attackingF2F7: 'Attacking f2 or f7', attraction: 'Attraction', capturingDefender: 'Capture the defender',
    castling: 'Castling', clearance: 'Clearance', collinearMove: 'Collinear move', defensiveMove: 'Defensive move', deflection: 'Deflection',
    discoveredAttack: 'Discovered attack', discoveredCheck: 'Discovered check', doubleCheck: 'Double check', enPassant: 'En passant',
    exposedKing: 'Exposed king', fork: 'Fork', hangingPiece: 'Hanging piece', interference: 'Interference', intermezzo: 'In-between move',
    kingsideAttack: 'Kingside attack', pin: 'Pin', promotion: 'Promotion', queensideAttack: 'Queenside attack', quietMove: 'Quiet move',
    sacrifice: 'Sacrifice', skewer: 'Skewer', trappedPiece: 'Trapped piece', underPromotion: 'Underpromotion', xRayAttack: 'X-ray attack',
    zugzwang: 'Zugzwang',
  }],
  ['Checkmates', {
    mate: 'Checkmate', mateIn1: 'Mate in 1', mateIn2: 'Mate in 2', mateIn3: 'Mate in 3', mateIn4: 'Mate in 4', mateIn5: 'Mate in 5 or more',
    anastasiaMate: 'Anastasia’s mate', arabianMate: 'Arabian mate', backRankMate: 'Back-rank mate', balestraMate: 'Balestra mate',
    blindSwineMate: 'Blind swine mate', bodenMate: 'Boden’s mate', cornerMate: 'Corner mate', doubleBishopMate: 'Double bishop mate',
    dovetailMate: 'Dovetail mate', epauletteMate: 'Epaulette mate', hookMate: 'Hook mate', killBoxMate: 'Kill box mate', morphysMate: 'Morphy’s mate',
    operaMate: 'Opera mate', pillsburysMate: 'Pillsbury’s mate', smotheredMate: 'Smothered mate', swallowstailMate: 'Swallow’s tail mate',
    triangleMate: 'Triangle mate', vukovicMate: 'Vuković mate',
  }],
  ['Game phase', {
    opening: 'Opening', middlegame: 'Middlegame', endgame: 'Endgame', bishopEndgame: 'Bishop endgame', knightEndgame: 'Knight endgame',
    pawnEndgame: 'Pawn endgame', queenEndgame: 'Queen endgame', queenRookEndgame: 'Queen and rook endgame', rookEndgame: 'Rook endgame',
  }],
  ['Goal', { advantage: 'Win an advantage', crushing: 'Win decisively', equality: 'Hold the balance' }],
  ['Length', { oneMove: 'One move', short: 'Short (2 moves)', long: 'Long (3 moves)', veryLong: 'Very long (4 or more moves)' }],
  ['Source', { master: 'Master games', masterVsMaster: 'Master vs master games', superGM: 'Super grandmaster games' }],
];
const LABELS = new Map(GROUPS.flatMap(([group, themes]) => Object.entries(themes).map(([key, label]) => [key, { group, label }] as const)));
const ORDER = [...GROUPS.map(([group]) => group), 'Other'];

/** A key the table does not know yet reads as words: "newMotif" becomes "New motif". */
export function themeLabel(key: string): string {
  const known = LABELS.get(key)?.label;
  if (known) return known;
  const words = key.replace(/([a-z])([A-Z0-9])/g, '$1 $2').toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The served themes in their groups, each sorted by name; groups with no served theme are left out. */
export function themeGroups(keys: readonly string[]): { group: string; themes: { key: string; label: string }[] }[] {
  const groups = new Map<string, { key: string; label: string }[]>();
  for (const key of keys) {
    const group = LABELS.get(key)?.group ?? 'Other';
    groups.set(group, [...groups.get(group) ?? [], { key, label: themeLabel(key) }]);
  }
  return ORDER.filter(group => groups.has(group))
    .map(group => ({ group, themes: groups.get(group)!.sort((a, b) => a.label.localeCompare(b.label)) }));
}
