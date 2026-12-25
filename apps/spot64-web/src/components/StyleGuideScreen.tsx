import { useState, type CSSProperties, type ReactNode } from 'react';
import { applyAppearance, readAppearance, type Appearance } from '../appearance';
import { ErrorNotice } from './ErrorNotice';
import { Icon, ICON_NAMES } from './Icon';
import { BoardWithPanel, CardRow, Column } from './Layout';
import { Button, Dialog, EmptyState, Field, ListRow, LoadingLine, Panel, ProgressBar, SegmentedControl, SettingRow, StatusLine } from './Primitives';
import { FeltPlate, LongList, MeterTable, Rules } from './Study';
import './StyleGuideScreen.css';

const COLOURS: [title: string, tokens: string[]][] = [
  ['Surfaces', ['--ground', '--surface', '--surface-2']],
  ['Text and lines', ['--ink', '--muted', '--line', '--border']],
  ['Actions and states', ['--accent', '--accent-ink', '--accent-soft', '--warning', '--success', '--scrim', '--transparent']],
  ['Board and graph', ['--board-light', '--board-dark', '--board-checkerboard', '--board-mark', '--board-mark-halo', '--board-mark-ring', '--board-mark-edge', '--board-select', '--board-mark-mistake', '--board-dest', '--board-dest-halo', '--board-check', '--board-premove', '--frame-light', '--frame-side', '--frame-shade', '--frame-edge', '--piece-lift', '--annotation-best', '--annotation-threat', '--annotation-alternative', '--walnut', '--walnut-2', '--walnut-3', '--oak', '--ivory', '--brass', '--brass-2', '--wood-line', '--wood-edge', '--wood-sheen', '--graph-light', '--graph-cursor']],
];
const TEXTURES = ['--tex-walnut', '--board-texture'];
const FONTS: [token: string, sample: string][] = [
  ['--heading', 'Every piece has its square'],
  ['--sans', 'Develop your pieces, castle early and watch the open files.'],
  ['--mono', '1. e4 e5 2. Nf3 Nc6 3. Bb5 a6  +0.32'],
];
const TYPE: [token: string, family: string][] = [
  ['--type-title', '--heading'], ['--type-heading', '--sans'], ['--type-body', '--sans'], ['--type-note', '--sans'],
];
const SHADOWS = ['--shadow'];
const RADII = ['--radius', '--radius-round'];
const SPACES = ['--space-1', '--space-2', '--space-3', '--space-4', '--space-6', '--space-8'];
const MOTION = ['--motion-small', '--motion-panel', '--ease'];
const LAYOUT = ['--control', '--board-frame', '--sidebar-expanded', '--sidebar-compact', '--canvas-max', '--canvas-board', '--reading-max', '--workspace-max', '--board-max', '--controls-min', '--controls-max', '--layout-gap', '--page-padding'];

function tokenValue(token: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(token).trim();
}

function Sample({ token, className, style, children }: { token: string; className: string; style?: CSSProperties; children?: ReactNode }) {
  return <li><div className={className} style={style}>{children}</div><code>{token}</code></li>;
}

function TokenTable({ caption, tokens }: { caption: string; tokens: string[] }) {
  return (
    <table>
      <caption>{caption}</caption>
      <thead><tr><th scope="col">Token</th><th scope="col">Value</th></tr></thead>
      <tbody>{tokens.map(token => <tr key={token}><th scope="row"><code>{token}</code></th><td>{tokenValue(token)}</td></tr>)}</tbody>
    </table>
  );
}

/** Every design token and shared component on one page, for design work and review. */
export function StyleGuideScreen() {
  const [appearance, setAppearance] = useState<Appearance>(readAppearance);
  const [tab, setTab] = useState<'moves' | 'lines' | 'notes'>('moves');
  const [dialogOpen, setDialogOpen] = useState(false);
  return (
    <Column className="style-guide">
      <header>
        <h1>Style guide</h1>
        <p>A rich board on a quiet table.</p>
      </header>
      <Panel title="Theme">
        {/* For this page view only; Settings holds the saved choice. */}
        <SegmentedControl label="Preview" value={appearance} onChange={value => { applyAppearance(value); setAppearance(value); }}
          options={[{ value: 'system', label: 'System' }, { value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }]} />
      </Panel>

      <Panel title="Colour">
        {COLOURS.map(([title, tokens]) => (
          <div key={title}>
            <h3>{title}</h3>
            <ul className="style-guide__grid">
              {tokens.map(token => <Sample key={token} token={token} className="style-guide__swatch" style={{ background: `var(${token})`, backgroundSize: token === '--board-checkerboard' ? '50% 50%' : undefined }} />)}
            </ul>
          </div>
        ))}
      </Panel>

      <Panel title="Board textures">
        <ul className="style-guide__grid style-guide__grid--wide">
          {TEXTURES.map(token => <Sample key={token} token={token} className="style-guide__texture" style={{ backgroundImage: `var(${token})` }} />)}
        </ul>
      </Panel>

      <Panel title="Type">
        {FONTS.map(([token, sample]) => (
          <div key={token} className="style-guide__line"><code>{token}</code><span style={{ fontFamily: `var(${token})`, fontSize: 'var(--type-heading)' }}>{sample}</span></div>
        ))}
        {TYPE.map(([token, family]) => (
          <div key={token} className="style-guide__line"><code>{token}</code><span style={{ fontFamily: `var(${family})`, fontSize: `var(${token})`, fontWeight: token === '--type-title' || token === '--type-heading' ? 650 : 400, fontVariantNumeric: 'lining-nums' }}>The knight on f5 rules the board 0123</span></div>
        ))}
        <p>Body text with a <a href="/">text link</a>, <code>inline code</code> and <span className="meta">quiet metadata</span>.</p>
      </Panel>

      <Panel title="Spacing, radius, shadow and motion">
        <h3>Spacing</h3>
        {SPACES.map(token => <div key={token} className="style-guide__line"><code>{token}</code><span className="style-guide__bar" style={{ width: `var(${token})` }} /></div>)}
        <h3>Radius</h3>
        <ul className="style-guide__grid">{RADII.map(token => <Sample key={token} token={token} className="style-guide__box" style={{ borderRadius: `var(${token})` }} />)}</ul>
        <h3>Shadow</h3>
        <ul className="style-guide__grid">{SHADOWS.map(token => <Sample key={token} token={token} className="style-guide__box" style={{ boxShadow: `var(${token})` }} />)}</ul>
        <TokenTable caption="Motion" tokens={MOTION} />
        <TokenTable caption="Layout" tokens={LAYOUT} />
      </Panel>

      <Panel title="Buttons">
        <div className="actions">
          <Button variant="primary">Primary</Button>
          <Button>Secondary</Button>
          <Button iconOnly aria-label="Board help" title="Board help"><Icon name="help" /></Button>
        </div>
      </Panel>

      <Panel title="Icons">
        <ul className="style-guide__grid">{ICON_NAMES.map(name => <li key={name}><Icon name={name} /> <code>{name}</code></li>)}</ul>
      </Panel>

      <Panel title="Tabs">
        <SegmentedControl label="Segmented control" value={tab} onChange={setTab} options={[{ value: 'moves', label: 'Moves' }, { value: 'lines', label: 'Engine lines' }, { value: 'notes', label: 'Notes' }]} />
      </Panel>

      <Panel title="Study">
        <FeltPlate label="Figures" figures={[{ label: 'Accuracy', value: '86%' }, { label: 'Puzzle rating', value: '1,512', note: 'after 25 puzzles' }]} />
        <MeterTable caption="Accuracy by phase" columns={['Phase', 'Accuracy', 'Moves']} rows={[
          { label: 'Opening', share: .93, value: '93%', sample: '30 of 40' }, { label: 'Endgame', share: null, value: 'Not enough games yet' }]} />
        <LongList items={['Fork', 'Pin', 'Skewer']} noun="skills" limit={2}>{shown => <ul>{shown.map(skill => <li key={skill}>{skill}</li>)}</ul>}</LongList>
        <div className="study-cards"><Button className="study-card"><strong>Puzzles</strong></Button></div>
        <Rules><p>Rules and limits stay one click away.</p></Rules>
      </Panel>

      <Panel title="Setting rows">
        <SettingRow title="Move sounds" note="Hear moves and captures." control={<input type="checkbox" aria-label="Move sounds" />} />
      </Panel>

      <Panel title="Inputs and menus">
        <div className="style-guide__form">
          <Field label="Display name" placeholder="Your name" hint="Other players do not see this name." />
          <Field label="Rating" defaultValue="abc" error="Enter a number from 100 to 3000." />
          <div className="ui-field"><label htmlFor="style-guide-menu">Opening</label>
            <select id="style-guide-menu"><option>Italian Game</option><option>Ruy Lopez</option><option>Queen's Gambit</option></select></div>
          <div className="ui-field"><label htmlFor="style-guide-notes">Notes</label><textarea id="style-guide-notes" rows={3} defaultValue="The rook belongs behind the passed pawn." /></div>
          <div className="ui-field"><label htmlFor="style-guide-off">Disabled</label><input id="style-guide-off" disabled defaultValue="Locked" /></div>
          <div><label><input type="checkbox" defaultChecked /> Move sounds</label><label><input type="radio" name="style-guide-radio" defaultChecked /> White</label><label><input type="radio" name="style-guide-radio" /> Black</label></div>
        </div>
      </Panel>

      <Panel title="Table">
        <table>
          <thead><tr><th scope="col">Round</th><th scope="col">White</th><th scope="col">Black</th><th scope="col">Result</th></tr></thead>
          <tbody>
            <tr><td>1</td><td>Morphy</td><td>Anderssen</td><td>1–0</td></tr>
            <tr><td>2</td><td>Anderssen</td><td>Morphy</td><td>½–½</td></tr>
          </tbody>
        </table>
      </Panel>

      <Panel title="List, progress and status">
        <ul style={{ padding: 0, margin: 0 }}>
          <ListRow label="Fork" description="Two pieces attacked at once." trailing={<Button>Practise</Button>} />
          <ListRow label="Pin" description="A piece that cannot move without loss." trailing={<Button>Practise</Button>} />
        </ul>
        <ProgressBar label="Daily puzzles" value={7} max={10} valueText="7 of 10" />
        <LoadingLine>Loading your games…</LoadingLine>
        <StatusLine>Game saved.</StatusLine>
        <StatusLine kind="error">The engine did not answer. Try again.</StatusLine>
        <p><ErrorNotice error={new TypeError('Failed to fetch')} action="load your games" /></p>
      </Panel>

      <EmptyState title="No games yet" action={<Button variant="primary">Import games</Button>}><p>Import a game, or play one, to start your review.</p></EmptyState>

      <Panel title="Dialog and toast">
        <Button onClick={() => setDialogOpen(true)}>Open dialog</Button>
        <h3>Toast</h3>
        <div className="ui-toast" role="note"><p>Puzzle solved. Rating +8.</p><Button>Next puzzle</Button></div>
        <Dialog open={dialogOpen} onClose={() => setDialogOpen(false)} title="Offer a draw?" description="Your opponent can accept or play on.">
          <Button variant="primary" onClick={() => setDialogOpen(false)}>Offer draw</Button>
        </Dialog>
      </Panel>
      <Panel title="Layouts">
        <p>Pages build on three layouts from <code>Layout.tsx</code>. <code>Column</code> holds a page: its heading, then its sections one below the other (this page is one).</p>
        <p><code>CardRow</code> puts cards two to a row and ends them level; a card with <code>data-span="row"</code> takes the whole row. Phones get one column.</p>
        <CardRow>
          <Panel title="Short card"><p>Ends level with its neighbour.</p></Panel>
          <Panel title="Longer card"><p>Two cards in a row end at the same line, however much each holds.</p><p>No card ends far above the other.</p></Panel>
          <Panel title="Whole row" data-span="row"><p>A card without a neighbour spans the row.</p></Panel>
        </CardRow>
        <p><code>BoardWithPanel</code> puts a side panel beside the board from 960 px, ending with the board, and below it on narrower windows.</p>
        <BoardWithPanel panelLabel="Example side panel" board={<div className="style-guide__board" aria-hidden="true" />}>
          <h2>Side panel</h2>
          <p>Its content stays at the top; the panel ends with the board.</p>
        </BoardWithPanel>
      </Panel>
    </Column>
  );
}
