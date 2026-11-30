import { measureAllPieces } from '../src/pieceCentring.test-helper.ts';

// Positive offsets are right/down; all values are percentages of the square.
console.table(measureAllPieces(process.argv[2]).map((row) => ({
  ...row,
  bboxX: row.bboxX.toFixed(2),
  bboxY: row.bboxY.toFixed(2),
  centroidX: row.centroidX.toFixed(2),
  centroidY: row.centroidY.toFixed(2),
})));
