import { useState, type CSSProperties, type ReactNode } from 'react';
import { applyAppearance, readAppearance, type Appearance } from '../appearance';
import { BoardWithPanel, CardRow, Column } from './Layout';
import { Button, Dialog, EmptyState, Field, ListRow, LoadingLine, Panel, ProgressBar, SegmentedControl, StatusLine } from './Primitives';
import './StyleGuideScreen.css';

const COLOURS: [title: string, tokens: string[]][] = [
  ['Materials', ['--walnut', '--walnut-2', '--walnut-3', '--mahogany', '--oak', '--maple', '--maple-2', '--ivory', '--felt', '--felt-2', '--felt-3', '--brass', '--brass-2']],
  ['Paper and panels', ['--ground', '--ground-2', '--surface', '--surface-2', '--field', '--button-top', '--button-bottom']],
  ['Text and lines', ['--ink', '--muted', '--border', '--line', '--focus', '--mark-ink', '--variation', '--comment']],
  ['Actions and states', ['--primary', '--primary-top', '--primary-bottom', '--primary-edge', '--primary-ink', '--selected', '--selected-ink', '--accent', '--success', '--danger', '--transparent']],
  ['On wood and felt', ['--wood-ink', '--wood-muted', '--wood-line', '--wood-button-top', '--wood-button-bottom', '--wood-edge', '--wood-sheen']],
  ['Meters', ['--meter-unlit', '--meter-good', '--meter-fair', '--meter-low']],
  ['Board', ['--board-light', '--board-dark', '--board-selection', '--board-checkerboard', '--board-frame', '--board-mark', '--board-mark-halo', '--board-mark-ring', '--board-mark-edge', '--board-select', '--frame-light', '--frame-side', '--frame-shade', '--frame-edge', '--board-mark-mistake', '--board-dest', '--board-dest-halo', '--board-check', '--board-premove', '--piece-lift', '--annotation-best', '--annotation-threat', '--annotation-alternative']],
  ['Light and shade', ['--edge-light', '--edge-shadow', '--wood-shade', '--scrim', '--page-vignette']],
];
const TEXTURES = ['--tex-walnut', '--tex-walnut-tall', '--tex-maple', '--tex-mahogany', '--tex-grain', '--mark-check'];
const FONTS: [token: string, sample: string][] = [
  ['--heading', 'Every piece has its square'],
  ['--sans', 'Develop your pieces, castle early and watch the open files.'],
  ['--mono', '1. e4 e5 2. Nf3 Nc6 3. Bb5 a6  +0.32'],
];
const TYPE: [token: string, family: string][] = [
  ['--type-title', '--heading'], ['--type-heading', '--heading'], ['--type-body', '--sans'], ['--type-note', '--sans'],
];
const SHADOWS = ['--shadow-sm', '--shadow', '--shadow-lg'];
const RADII = ['--radius-none', '--radius-sm', '--radius-md', '--radius-panel', '--radius-dialog', '--radius-round'];
const SPACES = ['--space-1', '--space-2', '--space-3', '--space-4', '--space-6', '--space-8', '--space-12', '--space-16'];
const MOTION = ['--motion-in', '--motion-out', '--motion-press', '--ease'];
const LAYOUT = ['--sidebar-expanded', '--sidebar-compact', '--canvas-max', '--canvas-board', '--reading-max', '--workspace-max', '--board-max', '--controls-min', '--controls-max', '--layout-gap', '--page-padding'];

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
        <p>The tournament-set design system: every token and shared component. All values come from tokens.css.</p>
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

      <Panel title="Wood and felt">
        <ul className="style-guide__grid style-guide__grid--wide">
          {TEXTURES.map(token => <Sample key={token} token={token} className="style-guide__texture" style={{ backgroundImage: `var(${token})`, backgroundSize: token === '--mark-check' ? 'contain' : undefined, backgroundRepeat: 'no-repeat', backgroundColor: token === '--mark-check' ? 'var(--felt)' : undefined }} />)}
        </ul>
        <h3>Surfaces</h3>
        <div className="style-guide__surfaces">
          <div className="wood-walnut on-wood"><strong>Walnut</strong><p>.wood-walnut .on-wood</p><Button>Button on walnut</Button></div>
          <div className="wood-mahogany on-wood"><strong>Mahogany</strong><p>.wood-mahogany .on-wood</p><Button>Button on mahogany</Button></div>
          <div className="felt on-wood"><strong>Felt</strong><p>.felt .on-wood</p><Button>Button on felt</Button></div>
          <div className="wood-maple"><strong>Maple</strong><p>.wood-maple</p></div>
        </div>
      </Panel>

      <Panel title="Type">
        {FONTS.map(([token, sample]) => (
          <div key={token} className="style-guide__line"><code>{token}</code><span style={{ fontFamily: `var(${token})`, fontSize: 'var(--type-heading)' }}>{sample}</span></div>
        ))}
        {TYPE.map(([token, family]) => (
          <div key={token} className="style-guide__line"><code>{token}</code><span style={{ fontFamily: `var(${family})`, fontSize: `var(${token})`, fontWeight: family === '--heading' ? 700 : 400, fontVariantNumeric: 'lining-nums' }}>The knight on f5 rules the board 0123</span></div>
        ))}
        <p>Body text with a <a href="#main-content">text link</a>, <code>inline code</code> and <span className="meta">quiet metadata</span>.</p>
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
          <Button variant="primary" disabled>Primary disabled</Button>
          <Button disabled>Secondary disabled</Button>
        </div>
      </Panel>

      <Panel title="Tabs">
        <SegmentedControl label="Segmented control" value={tab} onChange={setTab} options={[{ value: 'moves', label: 'Moves' }, { value: 'lines', label: 'Engine lines' }, { value: 'notes', label: 'Notes' }]} />
        <SegmentedControl label="Disabled" value="moves" disabled onChange={() => {}} options={[{ value: 'moves', label: 'Moves' }, { value: 'lines', label: 'Engine lines' }]} />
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
        <details><summary>Disclosure</summary><p>More detail opens below the summary.</p></details>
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
      </Panel>

      <EmptyState title="No games yet" action={<Button variant="primary">Import games</Button>}><p>Import a game, or play one, to start your review.</p></EmptyState>

      <Panel title="Dialog and toast">
        <Button onClick={() => setDialogOpen(true)}>Open dialog</Button>
        <h3>Toast</h3>
        <div className="ui-toast on-wood" role="note"><p>Puzzle solved. Rating +8.</p><Button>Next puzzle</Button></div>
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
