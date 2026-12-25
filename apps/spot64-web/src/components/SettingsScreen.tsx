import { FeedbackPanel } from './FeedbackPanel';
import { PuzzleLibraryPanel } from './PuzzleImport';
import { EndgameTablesPanel } from './EndgameTables';
import { UpdatesPanel } from './Updates';
import { ProgressReset } from './ProgressReset';
import { LocalExplanationSettings } from './LocalExplanationSettings';
import { PlayerNameSettings } from './PlayerNameSettings';
import { CoachSharingSettings } from './CoachSharingSettings';
import { RecordFiles } from './RecordFiles';
import { DocumentLink, DocumentViewer } from './DocumentViewer';
import type { BundledDocument } from './DocumentViewer';
import { useEffect, useId, useState } from 'react';
import { BoardPicture } from './BoardPicture';
import './SettingsScreen.css';
import { ListRow, Panel, SegmentedControl, StatusLine } from './Primitives';
import { applyBoardAppearance, GLIDE_OPTIONS, readGlide, saveGlide, BOARD_THEME_OPTIONS, PIECE_SET_OPTIONS, PROMOTION_PICKER_OPTIONS, pieceImage, readBoardAppearance, readPromotionPicker, saveBoardChoice, savePromotionPicker } from '../boardAppearance';
import type { BoardTheme, Glide, PieceSet, PromotionPickerLayout } from '../boardAppearance';
import { readBoardSounds, saveBoardSounds } from '../boardSounds';
import { NOTATION_SIZES, readNotationStyle, saveNotationStyle, type NotationStyle } from '../notationStyle';
import { San } from './San';
import { readHealthPanel, saveHealthPanel } from '../healthPanel';

import { APPEARANCE_STORAGE_KEY, applyAppearance, readAppearance } from '../appearance';
import type { Appearance } from '../appearance';

const APPEARANCE_OPTIONS = [
  { value: 'system', label: 'System' },
  { value: 'light', label: 'Light' },
  { value: 'dark', label: 'Dark' },
] as const;

const PIECE_SETS = PIECE_SET_OPTIONS.map((option) => ({
  ...option,
  preview: <span className="piece-swatch" aria-hidden="true">{['K', 'p'].map((code) => <img key={code} alt="" loading="lazy" src={pieceImage(option.value, code)} />)}</span>,
}));
const BOARD_THEMES = BOARD_THEME_OPTIONS.map((option) => ({
  ...option,
  preview: <span className="board-swatch" aria-hidden="true" data-board-theme={option.value}
    style={option.material === 'flat' ? undefined : { backgroundImage: `url('/textures/board-${option.value}.webp')` }} />,
}));
const NOTATION_PIECES = [{ value: 'figurines', label: 'Figurines' }, { value: 'letters', label: 'Letters' }] as const;
const NOTATION_LAYOUTS = [{ value: 'notation', label: 'Notation' }, { value: 'sheet', label: 'Score sheet' }] as const;

// Each label is its section's heading, so the index and the page use the same words.
const SECTIONS: [group: string, links: [label: string, id: string][]][] = [
  ['Your table', [['Appearance', 'settings-appearance'], ['Chessboard', 'settings-chessboard'], ['Moves and notation', 'settings-moves'], ['Sound and position health', 'settings-play']]],
  ['The app', [['Puzzle library', 'puzzle-library'], ['Endgame tables', 'endgame-tables'], ['Updates', 'app-updates'], ['Explanations', 'settings-explanations']]],
  ['Your record', [['Display name', 'settings-name'], ['Share with a coach', 'settings-coach-sharing'], ['Save and restore your record', 'settings-record-files'], ['Reset learning progress', 'settings-reset'], ['Send feedback', 'settings-feedback'], ['About and licences', 'settings-about']]],
];

/** Move to a section without a history entry, so Back leaves Settings. */
function goToSection(id: string) {
  const panel = document.getElementById(id);
  panel?.focus({ preventScroll: true });
  panel?.scrollIntoView();
}

/** Phones: one control instead of a screen of links. A button moves, so choosing alone changes nothing. */
function JumpTo() {
  const [section, setSection] = useState(SECTIONS[0][1][0][1]);
  return <form className="settings-jump" aria-label="Jump to a section" onSubmit={event => { event.preventDefault(); goToSection(section); }}>
    <label>Jump to <select value={section} onChange={event => setSection(event.target.value)}>
      {SECTIONS.map(([group, links]) => <optgroup key={group} label={group}>
        {links.map(([label, id]) => <option key={id} value={id}>{label}</option>)}
      </optgroup>)}
    </select></label>
    <button type="submit">Go</button>
  </form>;
}

export function SettingsScreen() {
  const [appearance, setAppearance] = useState<Appearance>(readAppearance);
  const [licence, setLicence] = useState<BundledDocument | null>(null);
  const [saveError, setSaveError] = useState(false);

  const [boardAppearance, setBoardAppearance] = useState(readBoardAppearance);
  const [pieceSaveError, setPieceSaveError] = useState(false);
  const [boardSaveError, setBoardSaveError] = useState(false);
  const [sounds, setSounds] = useState(readBoardSounds);
  const [soundSaveError, setSoundSaveError] = useState(false);
  const [glide, setGlide] = useState(readGlide);
  const [notation, setNotation] = useState(readNotationStyle);
  const [moveSaveError, setMoveSaveError] = useState(false);
  const [healthPanel, setHealthPanel] = useState(readHealthPanel);
  const [healthSaveError, setHealthSaveError] = useState(false);
  const [promotionPicker, setPromotionPicker] = useState(readPromotionPicker);
  const [promotionSaveError, setPromotionSaveError] = useState(false);
  const switchId = useId();

  useEffect(() => {
    applyBoardAppearance(boardAppearance);
  }, [boardAppearance]);

  function changeNotation(change: Partial<NotationStyle>) {
    const { style, saved } = saveNotationStyle(change);
    setNotation(style);
    setMoveSaveError(!saved);
  }

  function changePieceSet(pieceSet: PieceSet) {
    setBoardAppearance((current) => ({ ...current, pieceSet }));
    setPieceSaveError(!saveBoardChoice('pieceSet', pieceSet));
  }

  function changeBoardTheme(boardTheme: BoardTheme) {
    setBoardAppearance((current) => ({ ...current, boardTheme }));
    setBoardSaveError(!saveBoardChoice('boardTheme', boardTheme));
  }
  useEffect(() => {
    applyAppearance(appearance);
  }, [appearance]);

  function changeAppearance(next: Appearance) {
    setAppearance(next);
    try {
      window.localStorage.setItem(APPEARANCE_STORAGE_KEY, next);
      setSaveError(false);
    } catch {
      setSaveError(true);
    }
  }

  return (
    <section className="settings-screen working-screen" aria-labelledby="settings-title">
      <h1 id="settings-title">Settings</h1>
      <nav className="settings-index on-wood" aria-label="Settings sections">
        {SECTIONS.map(([group, links]) => <div key={group}>
          <p>{group}</p>
          <ul>{links.map(([label, id]) => <li key={id}><a href={`#${id}`} onClick={(event) => {
            event.preventDefault();
            goToSection(id);
          }}>{label}</a></li>)}</ul>
        </div>)}
      </nav>
      <JumpTo />
      <div className="settings-panels">
      <Panel id="settings-appearance" tabIndex={-1} title="Appearance">
        <p>Choose a light or dark appearance, or follow your device setting.</p>
        <SegmentedControl
          label="Colour scheme"
          value={appearance}
          options={APPEARANCE_OPTIONS}
          onChange={changeAppearance}
        />
        {saveError ? (
          <StatusLine kind="error">Appearance changed for this session. Your browser did not allow saving the preference.</StatusLine>
        ) : null}
      </Panel>
      <Panel id="settings-chessboard" tabIndex={-1} title="Chessboard" className="settings-board-appearance">
        <BoardPicture appearance={boardAppearance} ranks="1bPPn3/2N2N2/PPQ1PPPP/R1B1KB1R" />
        <SegmentedControl className="settings-piece-sets" label="Piece set" value={boardAppearance.pieceSet} options={PIECE_SETS} onChange={changePieceSet} />
        {pieceSaveError ? <StatusLine kind="error">Piece set changed for this session. Your browser did not allow saving the preference.</StatusLine> : null}
        <SegmentedControl className="settings-board-themes" label="Board palette" value={boardAppearance.boardTheme} options={BOARD_THEMES} onChange={changeBoardTheme} />
        {boardSaveError ? <StatusLine kind="error">Board palette changed for this session. Your browser did not allow saving the preference.</StatusLine> : null}
        <div className="settings-promotion-picker">
          <SegmentedControl<PromotionPickerLayout> label="Promotion picker" value={promotionPicker} options={PROMOTION_PICKER_OPTIONS}
            describedBy={`${switchId}-promotion`} onChange={next => { setPromotionPicker(next); setPromotionSaveError(!savePromotionPicker(next)); }} />
          <p className="meta" id={`${switchId}-promotion`}>Choose the piece in a row or column when your pawn promotes.</p>
          {promotionSaveError ? <StatusLine kind="error">Promotion picker changed for this session. Your browser did not allow saving the preference.</StatusLine> : null}
        </div>
      </Panel>
      <Panel id="settings-moves" tabIndex={-1} title="Moves and notation">
        <SegmentedControl<Glide> label="Glide speed" value={glide} options={GLIDE_OPTIONS} onChange={next => { setGlide(next); setMoveSaveError(!saveGlide(next)); }} />
        <p className="meta">How fast a piece glides to its square. Your device's reduced-motion setting always turns the glide off.</p>
        <SegmentedControl label="Pieces in the notation" value={notation.pieces} options={NOTATION_PIECES} onChange={pieces => changeNotation({ pieces })} />
        <SegmentedControl label="Move list layout" value={notation.layout} options={NOTATION_LAYOUTS} onChange={layout => changeNotation({ layout })} />
        <label>Notation size <select value={notation.size} onChange={event => changeNotation({ size: Number(event.target.value) })}>
          {Array.from({ length: NOTATION_SIZES.max - NOTATION_SIZES.min + 1 }, (_, i) => NOTATION_SIZES.min + i).map(size =>
            <option key={size} value={size}>{size} px</option>)}
        </select></label>
        <p className="settings-notation" data-testid="notation-sample">1. e4 e5 2. <San>Nf3 Nc6 3. Bb5</San> a6</p>
        {moveSaveError ? <StatusLine kind="error">The choice applies for this session. Your browser did not allow saving the preference.</StatusLine> : null}
      </Panel>
      <Panel id="settings-play" tabIndex={-1} title="Sound and position health">
        <div className="settings-switch">
          <label><input type="checkbox" checked={sounds} aria-describedby={`${switchId}-sounds`} onChange={event => {
            setSounds(event.target.checked);
            setSoundSaveError(!saveBoardSounds(event.target.checked));
          }} /> Move sounds</label>
          <p id={`${switchId}-sounds`}>Quiet, synthesised move, capture, check and game-end sounds are off by default and start after your first interaction. No audio is downloaded.</p>
          {soundSaveError ? <StatusLine kind="error">Sounds changed for this session. Your browser did not allow saving the preference.</StatusLine> : null}
        </div>
        <div className="settings-switch">
          <label><input type="checkbox" checked={healthPanel} aria-describedby={`${switchId}-health`} onChange={event => {
            setHealthPanel(event.target.checked);
            setHealthSaveError(!saveHealthPanel(event.target.checked));
          }} data-testid="health-panel-setting" /> Position health panel</label>
          <p id={`${switchId}-health`}>Bars beside the board for king safety, material, threats, piece activity, pawn structure, passed pawns and space, worked out straight from the position without the engine.</p>
          {healthSaveError ? <StatusLine kind="error">Position health changed for this session. Your browser did not allow saving the preference.</StatusLine> : null}
        </div>
      </Panel>
      <PuzzleLibraryPanel />
      <EndgameTablesPanel />
      <UpdatesPanel />
      <LocalExplanationSettings />
      <PlayerNameSettings />
      <CoachSharingSettings />
      <RecordFiles />
      <ProgressReset />
      <FeedbackPanel />
      <Panel id="settings-about" tabIndex={-1} title="About and licences">
        <p>Spot64 is a local-first chess study app. Play, review your games and practise with lessons grounded in your moves.</p>
        <p>Spot64 is free software licensed under the GNU General Public License, version 3 or later (GPL-3.0-or-later). Stockfish, python-chess and Chessground are also licensed under GPL-3.0-or-later.</p>
        <p><DocumentLink path="/licenses.html" onOpen={setLicence}>Read software and artwork licences</DocumentLink></p>
        <p>Inter, Playfair Display, Host Grotesk and JetBrains Mono are bundled with the app under the SIL Open Font License 1.1. No font service is contacted.</p>
        <ul className="settings-licences" aria-label="Bundled font licences">
          <ListRow label={<DocumentLink path="/fonts/inter-OFL.txt" onOpen={setLicence}>Inter licence</DocumentLink>} />
          <ListRow label={<DocumentLink path="/fonts/playfair-display-OFL.txt" onOpen={setLicence}>Playfair Display licence</DocumentLink>} />
          <ListRow label={<DocumentLink path="/fonts/host-grotesk-OFL.txt" onOpen={setLicence}>Host Grotesk licence</DocumentLink>} />
          <ListRow label={<DocumentLink path="/fonts/jetbrains-mono-OFL.txt" onOpen={setLicence}>JetBrains Mono licence</DocumentLink>} />
        </ul>
        {licence ? <DocumentViewer document={licence} onClose={() => setLicence(null)} /> : null}
      </Panel>
      </div>
    </section>
  );
}
