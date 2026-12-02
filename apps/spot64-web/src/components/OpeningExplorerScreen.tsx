import { useEffect, useRef, useState } from 'react';
import { Chess } from 'chess.js';
import { ApiClient } from '../api/client';
import type { OpeningFamilyRead } from '../api/types';
import { CoachBoard } from './CoachBoard';
import { resolveMove } from './moveEntry';
import { Button, Panel } from './Primitives';
import './Study.css';
import './WorkingScreens.css';

// The last curated list the server sent, so a returning player can still explore the
// lines offline. Mission checks stay server-only.
export const OPENING_FAMILIES_STORAGE_KEY = 'spot64.openingFamilies';

function savedFamilies(): OpeningFamilyRead[] | null {
  const saved = localStorage.getItem(OPENING_FAMILIES_STORAGE_KEY);
  if (saved === null) return null;
  try {
    const parsed: unknown = JSON.parse(saved);
    return Array.isArray(parsed) ? parsed as OpeningFamilyRead[] : null;
  } catch {
    return null;
  }
}

/** The server's families, else the saved list (offline), else null. */
async function loadFamilies(): Promise<{ families: OpeningFamilyRead[]; offline: boolean } | null> {
  try {
    const families = await ApiClient.getOpeningFamilies();
    localStorage.setItem(OPENING_FAMILIES_STORAGE_KEY, JSON.stringify(families));
    return { families, offline: false };
  } catch {
    const saved = savedFamilies();
    return saved === null ? null : { families: saved, offline: true };
  }
}

const LOAD_FAILED = 'Could not load opening families.';

export function OpeningExplorerScreen() {
  const [families, setFamilies] = useState<OpeningFamilyRead[] | null>(null);
  const [offline, setOffline] = useState(false);
  const [selectedFamily, setSelectedFamily] = useState<OpeningFamilyRead | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [missionResults, setMissionResults] = useState<Record<string, boolean>>({});
  const latestCheck = useRef({ version: 0 }).current;
  const chessRef = useRef<Chess | null>(null);
  if (chessRef.current === null) chessRef.current = new Chess();
  const chess = chessRef.current;
  const [position, setPosition] = useState(() => ({ fen: chess.fen(), pgn: chess.pgn() }));
  const [status, setStatus] = useState<string>();

  useEffect(() => {
    let active = true;
    void loadFamilies().then(loaded => {
      if (!active) return;
      if (loaded === null) {
        setError(LOAD_FAILED);
        return;
      }
      setFamilies(loaded.families);
      setOffline(loaded.offline);
    });
    return () => { active = false; latestCheck.version++; };
  }, [latestCheck]);

  const retryLoad = async () => {
    const checkBefore = latestCheck.version;
    setError(null);
    const loaded = await loadFamilies();
    if (loaded === null) {
      setError(LOAD_FAILED);
      return;
    }
    if (!loaded.offline) setFamilies(loaded.families);
    setOffline(loaded.offline);
    // Check the opening on the board again now that the server may be reachable, unless
    // another opening or move started its own check while the list was loading.
    if (selectedFamily !== null && latestCheck.version === checkBefore) updateMissions(selectedFamily);
  };

  const updateMissions = (family: OpeningFamilyRead) => {
    const request = ++latestCheck.version;
    const moves = chess.history({ verbose: true }).map(move => move.lan);
    setMissionResults({});
    setError(null);
    void Promise.all(family.missions.map(async mission => {
      const result = await ApiClient.checkOpeningMission(family.id, mission.id, moves);
      return [mission.id, result.met] as const;
    })).then(results => {
      if (request === latestCheck.version) setMissionResults(Object.fromEntries(results));
    }).catch(() => {
      if (request === latestCheck.version) setError('Could not check the missions.');
    });
  };

  const handleMove = (uci: string) => {
    if (selectedFamily === null) return;
    const resolved = resolveMove(chess, uci);
    if (resolved.kind !== 'move') throw new Error('Could not apply opening move.');
    const { from, to, promotion } = resolved.move;
    chess.move({ from, to, promotion });
    setPosition({ fen: chess.fen(), pgn: chess.pgn() });
    setStatus(undefined);
    updateMissions(selectedFamily);
  };

  const loadFamily = (family: OpeningFamilyRead) => {
    chess.reset();
    try {
      for (const move of family.moves) chess.move(move);
    } catch {
      latestCheck.version++;
      chess.reset();
      setSelectedFamily(null);
      setMissionResults({});
      setError(`Could not load ${family.name}.`);
      setPosition({ fen: chess.fen(), pgn: chess.pgn() });
      setStatus(undefined);
      return;
    }

    setSelectedFamily(family);
    setPosition({ fen: chess.fen(), pgn: chess.pgn() });
    setStatus(`The ${family.name} line ends here. Continue with your own moves. ${chess.turn() === 'w' ? 'White' : 'Black'} to move.`);
    updateMissions(family);
  };

  return (
    <div className="opening-explorer working-screen" data-testid="opening-explorer">
      <header><p className="eyebrow">Library</p><h1>Opening Explorer</h1></header>
      <div className="board-workspace">
        <div className="board-workspace__board">
          <CoachBoard fen={position.fen} pgn={position.pgn} orientation={selectedFamily?.learner_colour}
            statusLabel={status} onMove={selectedFamily === null ? undefined : handleMove} testId="chessground-board" />
        </div>
        <Panel className="board-workspace__side working-controls" aria-label="Opening study controls">
          <section className="working-controls__section">
            <h2>Families</h2>
            {families === null && error === null && <p role="status">Loading openings…</p>}
            {offline && <p role="status">Not connected: these are the openings from your last visit. Missions are checked when you are connected again.</p>}
            {error && <p role="alert">{error}</p>}
            {(offline || families === null && error !== null) && <Button onClick={() => void retryLoad()}>Try again</Button>}
            <ul className="family-list">
              {families?.map(family => (
                <li key={family.id}>
                  <Button aria-pressed={selectedFamily?.id === family.id} onClick={() => loadFamily(family)}>{family.name}</Button>
                  <p>{family.moves.map((move, index) => index % 2 ? move : `${index / 2 + 1}. ${move}`).join(' ')}</p>
                </li>
              ))}
            </ul>
          </section>
          {selectedFamily === null ? <p>Choose an opening family to study its moves and try its missions.</p> : (
            <section className="working-controls__section family-details" data-testid="family-details">
              <h3>{selectedFamily.name}</h3>
              <h4>What this opening teaches</h4>
              <p>{selectedFamily.instructional_purpose}</p>
              <Button onClick={() => loadFamily(selectedFamily)}>Back to the start of the line</Button>
              <h4>Missions</h4>
              <ul className="working-list">
                {selectedFamily.missions.map(mission => (
                  <li key={mission.id}>
                    {missionResults[mission.id] === false ? <p role="status">Not yet: {mission.description}</p> : <>
                      <p>{mission.description}</p>
                      {missionResults[mission.id] === true && <p role="status">Mission met.</p>}
                      {missionResults[mission.id] === undefined && error === null && <p role="status">Checking mission…</p>}
                    </>}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </Panel>
      </div>
    </div>
  );
}
