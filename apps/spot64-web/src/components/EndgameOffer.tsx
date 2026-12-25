import { Chess } from 'chess.js';
import { useMemo, useState } from 'react';
import { ApiRequestError } from '../api/client';
import { isDesktop } from '../platform';
import { useEndgameTables } from './EndgameTables';
import { ErrorNotice } from './ErrorNotice';
import { Button, StatusLine } from './Primitives';

const dismissal = 'spot64-five-piece-offer-dismissed';

function fivePieceMaterial(fen: string): [string, string] | null {
  const [ranks, , castling] = fen.split(' ');
  const pieces = ranks.match(/[kqrnbp]/gi);
  if (pieces?.length !== 5 || castling !== '-' || new Chess(fen).isGameOver()) return null;
  // The verified file names sort each side as KQRBNP. Either side can come first.
  const side = (order: string) => Array.from(order, piece => pieces.filter(value => value === piece).join('')).join('').toUpperCase();
  return [side('KQRBNP'), side('kqrbnp')];
}

function wasDismissed() {
  try { return localStorage.getItem(dismissal) === 'true'; }
  catch { return false; }
}

function FivePieceOffer({ material }: { material: [string, string] }) {
  const { state, running, unavailable, connectionError, actionError, pending, connect, act } = useEndgameTables();
  const [dismissed, setDismissed] = useState(wasDismissed);
  const [white, black] = material;
  const installed = state?.installed;
  const covered = installed?.complete || installed?.covered_materials?.some(known => known === `${white}v${black}` || known === `${black}v${white}`);
  const failure = connectionError ?? actionError ?? (state?.status === 'failed' ? new ApiRequestError(state.error ?? 'Could not download the tables', 500, state.error_code) : null);
  if (unavailable || (!running && (covered || dismissed || (!state && !failure)))) return null;

  const remaining = state && Math.max(1, Math.ceil((state.bytes_total - state.bytes_done) / 1_000_000));
  return <div className="endgame-offer">
    <StatusLine kind={failure === null ? 'status' : 'error'}>
      {failure !== null ? <ErrorNotice error={failure} action="download the tables" compact /> : running
        ? state?.status === 'cancelling' ? 'Cancelling…' : 'Downloading exact endgame results…'
        : `Exact endgame results need a download of ${remaining} MB.`}
      {running && state ? <progress aria-label="Downloading endgame tables" value={state.bytes_done} max={state.bytes_total} /> : null}
    </StatusLine>
    <Button disabled={pending || state?.status === 'cancelling'} onClick={() => {
      if (!running && connectionError !== null) void connect();
      else void act(running ? 'cancel' : 'download');
    }}>{running ? 'Cancel' : failure !== null ? 'Try again' : 'Download'}</Button>
    {!running && <Button onClick={event => {
      event.currentTarget.closest('section')?.querySelector<HTMLButtonElement>('[role="switch"]')?.focus();
      setDismissed(true);
      try { localStorage.setItem(dismissal, 'true'); }
      catch { /* Still dismissed until this pane closes. */ }
    }}>Not now</Button>}
  </div>;
}

export function EndgameOffer({ fen }: { fen: string }) {
  const material = useMemo(() => isDesktop() ? fivePieceMaterial(fen) : null, [fen]);
  return material ? <FivePieceOffer material={material} /> : null;
}
