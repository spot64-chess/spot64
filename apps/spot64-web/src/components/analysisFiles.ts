export function downloadGame(pgn: string) {
  const url = URL.createObjectURL(new Blob([pgn], { type: 'text/plain' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'analysis.pgn';
  link.click();
  URL.revokeObjectURL(url);
}
