import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { APPEARANCE_STORAGE_KEY, applyAppearance, readAppearance, type Appearance } from '../appearance';
import { applyBoardAppearance, BOARD_THEME_OPTIONS, PIECE_SET_OPTIONS, pieceImage, readBoardAppearance, readPieceSlide, saveBoardChoice, savePieceSlide } from '../boardAppearance';
import { readBoardSounds, saveBoardSounds } from '../boardSounds';
import { COACH_TONES, readCoachTone, readExperimentalCoach, saveCoachTone, saveExperimentalCoach } from '../experimentalCoach';
import { readHealthPanel, saveHealthPanel } from '../healthPanel';
import { NOTATION_SIZES, readNotationStyle, saveNotationStyle, type NotationStyle } from '../notationStyle';
import { isDesktop, showServerLog } from '../platform';
import { BoardPicture } from './BoardPicture';
import { DocumentLink, DocumentViewer, type BundledDocument } from './DocumentViewer';
import { EndgameTablesPanel } from './EndgameTables';
import { errorNotice } from './ErrorNotice';
import { FeedbackPanel } from './FeedbackPanel';
import { Column } from './Layout';
import { LocalExplanationSettings } from './LocalExplanationSettings';
import { PlayerNameSettings } from './PlayerNameSettings';
import { Button, SegmentedControl, SettingRow, StatusLine } from './Primitives';
import { ProgressReset } from './ProgressReset';
import { PuzzleLibraryPanel } from './PuzzleImport';
import { RecordFiles } from './RecordFiles';
import { AppLink } from './AppLink';
import { San } from './San';
import { SettingsDialogRow } from './SettingsDialogRow';
import { UpdateAbout, UpdatesPanel } from './Updates';
import './SettingsScreen.css';

const APPEARANCE_OPTIONS = [
  { value: 'system', label: 'System' }, { value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' },
] as const;
const NOTATION_PIECES = [{ value: 'figurines', label: 'Figurines' }, { value: 'letters', label: 'Letters' }] as const;
const NOTATION_LAYOUTS = [{ value: 'notation', label: 'Notation' }, { value: 'sheet', label: 'Score sheet' }] as const;
const SIZES = Array.from({ length: NOTATION_SIZES.max - NOTATION_SIZES.min + 1 }, (_, i) => NOTATION_SIZES.min + i);
const PIECE_SETS = PIECE_SET_OPTIONS.map(option => ({ ...option,
  preview: <span className="settings-piece-swatch" aria-hidden="true"><img alt="" src={pieceImage(option.value, 'K')} /><img alt="" src={pieceImage(option.value, 'p')} /></span>,
}));
const BOARD_THEMES = BOARD_THEME_OPTIONS.map(option => ({ ...option,
  preview: <span className="settings-board-swatch" aria-hidden="true" data-board-theme={option.value}
    style={option.material === 'flat' ? undefined : { backgroundImage: `url('/textures/board-${option.value}.webp')` }} />,
}));

function Group({ title, children }: { title: string; children: ReactNode }) {
  const heading = useId();
  return <section className="settings-group" aria-labelledby={heading}>
    <h2 id={heading}>{title}</h2>
    {children}
  </section>;
}

const OLD_ANCHORS: Readonly<Record<string, string>> = {
  'settings-chessboard': 'settings-pieces',
  'settings-moves': 'settings-notation-pieces',
  'settings-play': 'settings-sounds',
  'settings-name': 'settings-display-name',
  'settings-explanations': 'settings-local-explanations',
  'settings-record-files': 'settings-save-record',
  'settings-reset': 'settings-start-over',
  'settings-feedback': 'settings-send-feedback',
  'settings-play-puzzles': 'puzzle-library',
  'settings-release-notes': 'settings-version',
};

function SettingsBoard() {
  const [appearance, setAppearance] = useState<Appearance>(readAppearance);
  const [board, setBoard] = useState(readBoardAppearance);
  const [sounds, setSounds] = useState(readBoardSounds);
  const [slide, setSlide] = useState(readPieceSlide);
  const [notation, setNotation] = useState(readNotationStyle);
  const [healthPanel, setHealthPanel] = useState(readHealthPanel);
  const [coach, setCoach] = useState(readExperimentalCoach);
  const [tone, setTone] = useState(readCoachTone);
  const [unsaved, setUnsaved] = useState<ReadonlySet<string>>(() => new Set());

  useEffect(() => { applyBoardAppearance(board); }, [board]);
  useEffect(() => { applyAppearance(appearance); }, [appearance]);

  function saved(key: string, ok: boolean) {
    setUnsaved(current => {
      if (current.has(key) === !ok) return current;
      const next = new Set(current);
      if (ok) next.delete(key); else next.add(key);
      return next;
    });
  }
  function note(key: string, normal?: ReactNode) {
    return unsaved.has(key) ? <StatusLine kind="error">This choice lasts until you close Spot64.</StatusLine> : normal;
  }
  function changeNotation(change: Partial<NotationStyle>, key: string) {
    const outcome = saveNotationStyle(change);
    setNotation(outcome.style);
    saved(key, outcome.saved);
  }
  const pieces = PIECE_SETS.find(option => option.value === board.pieceSet)!;
  const palette = BOARD_THEMES.find(option => option.value === board.boardTheme)!;

  return <Group title="Board">
    <SettingRow id="settings-appearance" title="Colour scheme" note={note('appearance')} control={
      <SegmentedControl className="settings-segmented" label="Colour scheme" value={appearance} options={APPEARANCE_OPTIONS} onChange={next => {
        setAppearance(next);
        try { localStorage.setItem(APPEARANCE_STORAGE_KEY, next); saved('appearance', true); }
        catch { saved('appearance', false); }
      }} />
    } />
    <SettingsDialogRow id="settings-pieces" title="Piece set" note={note('pieces')} className="settings-picture-row" action={<>{pieces.preview}{pieces.label}</>} actionLabel={`${pieces.label} — change piece set`}>
      <BoardPicture appearance={board} ranks="1bPPn3/2N2N2/PPQ1PPPP/R1B1KB1R" />
      <SegmentedControl className="settings-picker settings-segmented" label="Piece set" value={board.pieceSet} options={PIECE_SETS} onChange={pieceSet => {
        setBoard(current => ({ ...current, pieceSet }));
        saved('pieces', saveBoardChoice('pieceSet', pieceSet));
      }} />
      {note('pieces')}
    </SettingsDialogRow>
    <SettingsDialogRow id="settings-board" title="Board palette" note={note('board')} className="settings-picture-row" action={<>{palette.preview}{palette.label}</>} actionLabel={`${palette.label} — change board palette`}>
      <BoardPicture appearance={board} ranks="1bPPn3/2N2N2/PPQ1PPPP/R1B1KB1R" />
      <SegmentedControl className="settings-picker settings-segmented" label="Board palette" value={board.boardTheme} options={BOARD_THEMES} onChange={boardTheme => {
        setBoard(current => ({ ...current, boardTheme }));
        saved('board', saveBoardChoice('boardTheme', boardTheme));
      }} />
      {note('board')}
    </SettingsDialogRow>
    <SettingRow id="settings-notation-pieces" title="Pieces in notation" note={note('notation-pieces')} control={
      <SegmentedControl className="settings-segmented" label="Pieces in the notation" value={notation.pieces} options={NOTATION_PIECES} onChange={pieces => changeNotation({ pieces }, 'notation-pieces')} />
    } />
    <SettingRow title="Notation size" note={note('notation-size', <span className="settings-notation" data-testid="notation-sample">1. e4 e5 2. <San>Nf3 Nc6 3. Bb5</San> a6</span>)} control={
      <select aria-label="Notation size" value={notation.size} onChange={event => changeNotation({ size: Number(event.target.value) }, 'notation-size')}>
        {SIZES.map(size => <option key={size} value={size}>{size} px</option>)}
      </select>
    } />
    <SettingRow title="Move list layout" note={note('notation-layout')} control={
      <SegmentedControl className="settings-segmented" label="Move list layout" value={notation.layout} options={NOTATION_LAYOUTS} onChange={layout => changeNotation({ layout }, 'notation-layout')} />
    } />
    <SettingRow id="settings-sounds" title="Move sounds" note={note('sounds')} control={
      <input type="checkbox" aria-label="Move sounds" checked={sounds} onChange={event => {
        setSounds(event.target.checked);
        saved('sounds', saveBoardSounds(event.target.checked));
      }} />
    } />
    <SettingRow title="Slide pieces" note={note('slide', 'Reduced motion on your device also turns this off.')} control={
      <input type="checkbox" aria-label="Slide pieces" checked={slide} onChange={event => {
        setSlide(event.target.checked);
        saved('slide', savePieceSlide(event.target.checked));
      }} />
    } />
    <SettingRow title="Position health panel" note={note('health', 'See position meters beside the board.')} control={
      <input type="checkbox" aria-label="Position health panel" checked={healthPanel} onChange={event => {
        setHealthPanel(event.target.checked);
        saved('health', saveHealthPanel(event.target.checked));
      }} data-testid="health-panel-setting" />
    } />
    <SettingRow id="settings-experimental-coach" title="Experimental coach" note={note('coach', 'In Review, Explain my move also shows why a new coach thinks your move was wrong. It can be mistaken.')} control={
      <input type="checkbox" aria-label="Experimental coach" checked={coach} onChange={event => {
        setCoach(event.target.checked);
        saved('coach', saveExperimentalCoach(event.target.checked));
      }} />
    } />
    {coach && <SettingRow title="Tone of the coach" note={note('coach-tone', 'It changes the words, never the chess.')} control={
      <select aria-label="Tone of the coach" value={tone} onChange={event => {
        const chosen = COACH_TONES.find(option => option.value === event.target.value)!.value;
        setTone(chosen);
        saved('coach-tone', saveCoachTone(chosen));
      }}>
        {COACH_TONES.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
    } />}
  </Group>;
}

function About() {
  const [licence, setLicence] = useState<BundledDocument | null>(null);
  const [logError, setLogError] = useState<ReactNode>(null);
  return <Group title="About">
    <UpdateAbout />
    <SettingRow id="settings-about" title="Licences" control={<DocumentLink path="/licenses.html" onOpen={setLicence}>Read licences and board standards</DocumentLink>}>
      {licence ? <DocumentViewer document={licence} onClose={() => setLicence(null)} /> : null}
    </SettingRow>
    <SettingsDialogRow id="settings-send-feedback" title="Send feedback" note="GitHub receives your draft and optional version line, not your games." action="Write feedback">
      <FeedbackPanel />
    </SettingsDialogRow>
    {isDesktop() ? <SettingRow title="Desktop log" note={logError ? <StatusLine kind="error">{logError}</StatusLine> : 'The log stays on your computer unless you share it.'} control={
      <Button onClick={() => {
        setLogError(null);
        void showServerLog().catch(error => setLogError(errorNotice(error, 'show the log file')));
      }}>Show log file</Button>
    } /> : null}
  </Group>;
}

export function SettingsScreen({ onNavigate }: { onNavigate?: (path: string) => void } = {}) {
  const screen = useRef<HTMLDivElement>(null);
  useEffect(() => {
    function openAnchor() {
      const hash = window.location.hash.slice(1);
      const row = document.getElementById(OLD_ANCHORS[hash] ?? hash)
        ?? (hash === 'settings-record-files' ? document.getElementById('settings-restore-record') : null);
      if (!row || !screen.current?.contains(row)) return;
      row.focus();
      row.querySelector<HTMLButtonElement>('button[data-settings-open]')?.click();
    }
    // App focuses the main landmark when the route changes; the bookmarked row wins after that.
    const frame = requestAnimationFrame(openAnchor);
    window.addEventListener('hashchange', openAnchor);
    return () => { cancelAnimationFrame(frame); window.removeEventListener('hashchange', openAnchor); };
  }, []);

  return <Column className="settings-screen">
    <header><h1>Settings</h1></header>
    <div className="settings-rows" ref={screen}>
      <SettingsBoard />
      <Group title="Downloads">
        <PuzzleLibraryPanel />
        <EndgameTablesPanel />
        <LocalExplanationSettings />
        <UpdatesPanel />
      </Group>
      <Group title="You">
        <SettingsDialogRow id="settings-display-name" title="Your name" action="Edit name"><PlayerNameSettings /></SettingsDialogRow>
        <SettingRow id="settings-coach-sharing" title="Share with a coach" note="Your coach sees your skills, mistakes, ratings and progress, but cannot open your games." control={<AppLink path="/coach?share=1" onNavigate={onNavigate}>Open sharing</AppLink>} />
        <SettingRow title="Your students" control={<AppLink path="/coach" onNavigate={onNavigate}>Open students</AppLink>} />
        <RecordFiles />
        <SettingsDialogRow id="settings-start-over" title="Start over" note="Clear learning progress. Keep your games and analyses unless you choose to delete them." action="Review reset"><ProgressReset /></SettingsDialogRow>
      </Group>
      <About />
    </div>
  </Column>;
}
