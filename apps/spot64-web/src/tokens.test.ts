import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import ts from 'typescript';
import { describe, expect, it } from 'vitest';

const source = resolve(process.cwd(), 'src');
const contents = (name: string) => readFileSync(resolve(source, name), 'utf8');
// The lint test writes its probes beside the sources for a moment.
const files = readdirSync(source, { recursive: true, encoding: 'utf8' }).filter(name => !name.startsWith('lint-error-test-'));
const stylesheets = files.filter(name => name.endsWith('.css'));
const css = contents('tokens.css');

function block(selector: string): Record<string, string> {
  const start = css.indexOf(`${selector} {`);
  expect(start, selector).toBeGreaterThanOrEqual(0);
  const body = css.slice(css.indexOf('{', start) + 1, css.indexOf('}', start));
  return Object.fromEntries([...body.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(([, name, value]) => [name, value]));
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map(index => {
    const channel = Number.parseInt(hex.slice(index, index + 2), 16) / 255;
    return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [x, y] = [luminance(a), luminance(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

const root = block(':root');
const darkRoles = block(":root[data-appearance='dark']");

/** [foreground, backgrounds, minimum]: 4.5 for text, 3 for controls and marks (WCAG AA). */
const SURFACES = ['--ground', '--surface', '--surface-2', '--accent-soft'];
const PAIRS: [string, string[], number][] = [
  ...['--ink', '--muted', '--warning', '--success'].map((name): [string, string[], number] => [name, SURFACES, 4.5]),
  ['--accent-ink', ['--accent'], 4.5],
  ['--border', SURFACES, 3],
  ['--accent', SURFACES, 3],
];

for (const [theme, tokens] of [['light', root], ['dark', { ...root, ...darkRoles }]] as const) {
  describe(`${theme} contrast`, () => {
    for (const [foreground, backgrounds, minimum] of PAIRS) {
      it.each(backgrounds)(`${foreground} on %s is at least ${minimum}:1`, background => {
        expect(contrast(tokens[foreground], tokens[background])).toBeGreaterThanOrEqual(minimum);
      });
    }
  });
}

// The player sets the notation size, so moves follow it instead.
const textSize = String.raw`(?:var\(--type-(?:title|heading|body|note)\)|var\(--notation-size(?:, var\(--type-body\))?\))`;
const allowedSize = new RegExp(String.raw`^(?:inherit|${textSize}|(?:\d{3} )?${textSize}/[\d.]+(?:px)? var\(--(?:heading|sans|mono)\))$`);

describe('text sizes', () => {
  const size = (name: string) => Number.parseFloat(root[`--type-${name}`]);

  it('are four, each clearly apart from the next', () => {
    expect(Object.keys(root).filter(name => name.startsWith('--type-'))).toEqual(['--type-title', '--type-heading', '--type-body', '--type-note']);
    expect(size('title')).toBeGreaterThanOrEqual(size('heading') * 1.3);
    expect(size('heading')).toBeGreaterThanOrEqual(size('body') * 1.3);
    expect(size('body')).toBeGreaterThanOrEqual(size('note') * 1.2);
  });

  it.each(stylesheets)('%s sets no other', name => {
    const styles = contents(name).replace(/@font-face \{[^}]*\}/g, '');
    const others = [...styles.matchAll(/(?<![-\w])font(?:-size)?:\s*([^;}]+)/g)].map(([, value]) => value.trim()).filter(value => !allowedSize.test(value));
    expect(others).toEqual([]);
  });

  it.each(['15px', '.95em', 'calc(var(--type-body) * .9)', '600 14px/1 var(--type-note)', 'var(--type-note, 14px)', 'max(var(--type-note), 15px)'])('%s is another size', value => {
    expect(value).not.toMatch(allowedSize);
  });
});

it('the device dark theme and the chosen dark theme are the same', () => {
  expect(block(":root:not([data-appearance='light']):not([data-appearance='dark'])")).toEqual(darkRoles);
});

it('the window frame has the page’s colour in light and dark', () => {
  const page = readFileSync(resolve(process.cwd(), 'index.html'), 'utf8');
  for (const [scheme, tokens] of [['light', root], ['dark', darkRoles]] as const) {
    expect(page).toContain(`<meta name="theme-color" content="${tokens['--ground']}" media="(prefers-color-scheme: ${scheme})" />`);
  }
});

it('the number, mark and star inside the selected move have the foreground of the selected move', () => {
  const pane = readFileSync(resolve(process.cwd(), 'src/components/NotationPane.css'), 'utf8');
  const selected = [...pane.matchAll(/^([^\n{}]*\[aria-current='step'\][^\n{}]*) \{[^}]*?(?<![-\w])color: var\((--[\w-]+)\)/gm)];
  expect(selected.some(([, selector]) => selector.includes('.notation-number'))).toBe(true);
  expect(new Set(selected.map(([, , color]) => color))).toEqual(new Set(['--ink']));
});


const boardStyles = new Set(['pieces.css', 'components/Board.css', 'components/BoardPicture.css', 'components/boardMaterials.generated.css']);
/** The board's wood and brass. The win graph shares its colours, not its textures. */
const boardMaterial = /var\(--(?:walnut|oak|ivory|brass|graph|tex|wood|frame)(?:-|\))/;
const boardTexture = /var\(--(?:tex|wood|frame)-/;
const boardShadows = new Set([
  '.coach-board > .coach-board__frame', '.coach-board cg-container',
  '.coach-board cg-board square.last-move,\n.coach-board cg-board square.selected,\n.coach-board cg-board square.check',
  ".app-shell[data-viewport='phone'] .board-workspace .coach-board__frame",
  ".app-shell[data-viewport='phone'] .board-workspace .cg-wrap cg-container",
  '.board-picture', '.board-picture__squares',
]);
const fittedSpacing = new Set([
  '.visually-hidden', '.board-picture', '.coach-board > .coach-board__frame',
  ".app-shell[data-viewport='phone'] .board-workspace .cg-wrap coords.ranks coord",
  ".app-shell[data-viewport='phone'] .board-workspace .cg-wrap coords.files coord",
  '.figurine', '.evaluation-graph__cursor[data-selected]',
  '.analysis-screen .evaluation-graph__point', '.analysis-screen .evaluation-graph__point[data-unscored]',
  ".evaluation-graph__point[data-unscored][aria-pressed='true']",
  '.replay-rail__slider::-webkit-slider-thumb',
]);
const spacingToken = /^var\(--(?:space-[123468]|page-padding|layout-gap)\)$/;
const fittedSpace = /^(?:var\(--line-playback-room, 0\)|env\(safe-area-inset-bottom\))$/;

function spacingParts(value: string): string[] {
  const parts: string[] = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < value.length; i++) {
    const character = value[i];
    if (character === '(') depth++;
    if (character === ')') depth--;
    if (/\s/.test(character) && depth === 0) {
      if (i > start) parts.push(value.slice(start, i));
      start = i + 1;
    }
  }
  parts.push(value.slice(start));
  return parts;
}

function allowedSpacing(part: string): boolean {
  if (part === '0' || part === 'auto' || spacingToken.test(part) || fittedSpace.test(part)) return true;
  if (!/^(?:calc|max)\(/.test(part) || !part.includes('var(--')) return false;
  const arithmetic = part
    .replace(/var\(--(?:space-[123468]|page-padding|shell-clearance|notation-size|bar)\)|env\(safe-area-inset-bottom\)/g, '0')
    .replace(/\b(?:calc|max)\(/g, '(');
  return /^[\d.\s,()+*/%-]+$/.test(arithmetic);
}
const colourLiteral = /#[\da-f]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(/i;
const colourProbe = document.createElement('span').style;
// CanvasText follows the user's forced-colours palette; it isn't a fixed colour.
const colourKeyword = /^(?:none|currentcolor|canvastext|transparent|inherit|initial|unset|revert|auto)$/i;

function hasNamedColour(value: string): boolean {
  const plain = value.replace(/var\(--[\w-]+/g, '').replace(/url\([^)]*\)|'[^']*'|"[^"]*"/g, '');
  for (const [, word] of plain.matchAll(/(?<![\w.-])([a-z]+)(?![\w.-])/gi)) {
    if (colourKeyword.test(word)) continue;
    colourProbe.color = '';
    colourProbe.color = word;
    if (colourProbe.color !== '') return true;
  }
  return false;
}

it.each(stylesheets)('%s keeps colour, materials, shadow and spacing in their roles', name => {
  const board = boardStyles.has(name);
  const violations: string[] = [];
  const source = contents(name).replace(/\/\*[\s\S]*?\*\//g, '');
  for (const [, selectorText, declarations] of source.matchAll(/([^{}]+)\{([^{}]+)\}/g)) {
    const selector = selectorText.trim();
    for (const [, property, raw] of declarations.matchAll(/(?:^|;)\s*([\w-]+):\s*([^;]+)/g)) {
      const value = raw.trim().replace(/\s*!important$/, '');
      const figurine = name === 'components/Figurine.css' && property === '--figurine' && /^url\('\/pieces\/figurines\/[KQRBNP]\.svg'\)$/.test(value);
      const colour = colourLiteral.test(value) || (property !== 'grid-area' && hasNamedColour(value));
      if ((!board && name !== 'tokens.css' && colour)
        || (!board && name !== 'tokens.css' && (name === 'components/EvaluationGraph.css' ? boardTexture : boardMaterial).test(value))
        || (!board && name !== 'tokens.css' && !figurine && /(?:gradient|url)\(/.test(value))
        || (property === 'box-shadow' && value !== 'none' && value !== 'var(--shadow)' && !(board && boardShadows.has(selector)))
        || (/^(?:margin|padding|(?:row-|column-)?gap)(?:-|$)/.test(property) && !fittedSpacing.has(selector)
          && spacingParts(value).some(part => !allowedSpacing(part)))) {
        violations.push(selector + ' { ' + property + ': ' + value + ' }');
      }
    }
  }
  expect(violations).toEqual([]);
});

/** What an element's inline styles or an SVG text's size set that the stylesheets may not. A computed spacing can't be checked, so it belongs in a stylesheet. */
function inlineViolations(source: string): string[] {
  const file = ts.createSourceFile('inline.tsx', source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const violations: string[] = [];
  const visit = (node: ts.Node, styled: boolean): void => {
    const inside = styled || (ts.isJsxAttribute(node) && node.name.getText() === 'style');
    if (ts.isJsxAttribute(node) && /^font-?size$/i.test(node.name.getText())) violations.push(node.getText());
    if (inside && ts.isPropertyAssignment(node)) {
      const property = node.name.getText();
      const { initializer } = node;
      const value = ts.isStringLiteralLike(initializer) || ts.isNumericLiteral(initializer) ? initializer.text : null;
      const text = initializer.getText().replace(/['"`]/g, ' ');
      if (/^(?:margin|padding|(?:row|column)?gap)/i.test(property)
        ? value === null || !spacingParts(value).every(allowedSpacing)
        : /^font(?:Size)?$/.test(property) ? !allowedSize.test(value ?? '') && text !== ' var(${token}) '
        : colourLiteral.test(text) || /gradient\(/.test(text) || (value !== null && hasNamedColour(value))
          || (property === 'boxShadow' && !/^ (?:none|var\(--shadow\)|var\(\$\{token\}\)) $/.test(text))) violations.push(node.getText());
    }
    ts.forEachChild(node, child => visit(child, inside));
  };
  visit(file, false);
  return violations;
}

/** An arrow's label is part of the board and grows with it, as the pieces do. */
const boardLabels: Record<string, string[]> = { 'components/BoardVisualizations.tsx': ['fontSize="3.8"'] };
it.each(files.filter(name => name.endsWith('.tsx') && !name.includes('.test.')))('%s keeps text size, colour, shadow and spacing in their roles in its inline styles', name => {
  expect(inlineViolations(contents(name))).toEqual(boardLabels[name] ?? []);
});

it.each([
  "paddingInlineStart: `${depth * 0.75}rem`", "marginTop: 5", "gap: '5px'", "color: '#123456'", "color: 'red'", "background: 'linear-gradient(red, blue)'",
  "background: dark ? '#000' : 'var(--ground)'", "boxShadow: '0 1px 2px var(--line)'",
  "fontSize: 15", "fontSize: '15px'", "fontSize: large ? 'var(--type-body)' : '14px'", "font: '600 14px/1 var(--sans)'",
])('an inline style with %s is rejected', property => {
  expect(inlineViolations(`export const Probe = () => <i style={{ ${property} }} />;`)).toEqual([property]);
});

it('every icon has one size', () => {
  const sizes = stylesheets.flatMap(name => [...contents(name).matchAll(/svg[^{},]*\{([^}]*)\}/g)]
    .flatMap(([, rules]) => [...rules.matchAll(/(?<![-\w])(?:width|height):\s*(\d+px)/g)].map(([, size]) => size)));
  expect(new Set(sizes)).toEqual(new Set(['20px']));
});

it('every variable a style reads is defined somewhere', () => {
  const sources = files.filter(name => /\.(?:ts|tsx|css)$/.test(name) && !/\.test\./.test(name)).map(contents);
  const defined = new Set(sources.flatMap(source => [...source.matchAll(/(--[\w-]+)['"]?\]?\s*(?::|,)/g)].map(([, name]) => name)));
  const read = new Set(sources.flatMap(source => [...source.matchAll(/var\((--[\w-]+)\)/g)].map(([, name]) => name)));
  expect([...read].filter(name => !defined.has(name))).toEqual([]);
});

const scale = { '--motion-small': '150ms', '--motion-panel': '250ms' };
const durations = new Set(Object.keys(scale).map(token => `var(${token})`));
const ease = 'var(--ease)';
const waitBars = ".ui-loading::before,.play-strip[data-thinking]::after";

it('the motion scale contains only the two shared durations and has a reduced-motion state', () => {
  expect(Object.fromEntries(Object.entries(root).filter(([token]) => token.startsWith('--motion-')))).toEqual(scale);
  const reduced = css.match(/@media \(prefers-reduced-motion: reduce\)\s*\{\s*:root\s*\{([^}]*)\}/)?.[1] ?? '';
  expect(Object.fromEntries([...reduced.matchAll(/(--motion-[\w-]+):\s*(\S+);/g)].map(([, token, value]) => [token, value]))).toEqual({
    '--motion-small': '0ms', '--motion-panel': '0ms',
  });
});

function allowedMotion(property: string, track: string, wait: boolean): boolean {
  if (track === 'none') return true;
  // Showing the bar after a wait is an instantaneous change, even with reduced motion.
  if (wait && property === 'animation' && ['ui-wait-show 0s var(--wait-shown-after) forwards', 'ui-wait-run var(--wait-pace) var(--ease) infinite alternate'].includes(track)) return true;
  if (property.endsWith('-duration')) return durations.has(track);
  if (property.endsWith('-delay')) return /^(?:0s|0ms)$/.test(track);
  if (property.endsWith('-timing-function')) return track === ease;
  if (property === 'animation-iteration-count') return track === '1';

  const parts = spacingParts(track);
  if (parts.filter(part => durations.has(part)).length !== 1 || !parts.includes(ease)) return false;
  if (parts.some(part => !durations.has(part) && part !== ease && !/^[a-z][\w-]*$/i.test(part))) return false;
  return !parts.some(part => /^infinite$/i.test(part));
}

it.each(stylesheets)('%s uses only shared UI timing', name => {
  const source = contents(name).replace(/\/\*[\s\S]*?\*\//g, '');
  const unexpected: string[] = [];
  const motion = /(?:^|;)\s*((?:transition|animation)(?:-duration|-delay|-timing-function|-iteration-count)?):\s*([^;]+)/gi;
  for (const [, selector, declarations] of source.matchAll(/([^{}]+)\{([^{}]+)\}/g)) {
    const wait = name === 'components/Primitives.css' && selector.replace(/\s/g, '') === waitBars;
    for (const [, property, value] of declarations.matchAll(motion)) {
      const tracks = value.replace(/\s*!important\s*$/i, '').split(/,(?![^()]*\))/).map(track => track.trim());
      if (tracks.some(track => !allowedMotion(property, track, wait))) unexpected.push(`${selector.trim()} { ${property}: ${value.trim()} }`);
    }
  }
  expect(unexpected).toEqual([]);
});

const scripts = files.filter(name => /\.[cm]?[jt]sx?$/.test(name) && !/\.test\./.test(name));
// Chessground uses the shared board glide; lesson playback schedules positions, not UI animations.
const chessgroundGlide = new Map([
  ['components/CoachBoard.tsx', 'boardAnimation(motion?.matches)'],
  ['components/VariantAnalysisBoard.tsx', 'animation()'],
]);
const motionName = /^(?:(?:animation|transition)(?:-?(?:duration|delay|timing-?function|iteration-?count))?|--motion-[\w-]+)$/i;
const motionApi = /^(?:animate|Animation|KeyframeEffect|updateTiming|startViewTransition)$/;
const inlineMotion = /(?:^|[;{])\s*(?:animation|transition)(?:-[\w-]+)?\s*:/i;

function memberName(node: ts.Node | undefined): string {
  if (!node) return '';
  if (ts.isPropertyAccessExpression(node)) return node.name.text;
  if (ts.isElementAccessExpression(node)) return memberName(node.argumentExpression);
  return ts.isIdentifier(node) || ts.isStringLiteralLike(node) ? node.text : '';
}

it('runtime scripts leave UI motion timing to the shared stylesheet scale', () => {
  const unexpected: string[] = [];
  for (const name of scripts) {
    const text = contents(name);
    if (!/animation|transition|animate|keyframe|updateTiming/i.test(text)) continue;
    const script = ts.createSourceFile(name, text, ts.ScriptTarget.Latest, true);
    const visit = (node: ts.Node) => {
      let found = false;
      if (ts.isPropertyAssignment(node) || ts.isJsxAttribute(node) || ts.isShorthandPropertyAssignment(node)) {
        const member = memberName(node.name);
        found = motionName.test(member) && !(member === 'animation' && ts.isPropertyAssignment(node)
          && node.initializer.getText(script) === chessgroundGlide.get(name));
      } else if (ts.isBinaryExpression(node) && node.operatorToken.kind === ts.SyntaxKind.EqualsToken) {
        found = motionName.test(memberName(node.left));
      } else if (ts.isCallExpression(node) || ts.isNewExpression(node)) {
        const member = memberName(node.expression);
        found = motionApi.test(member) || (member === 'setProperty' && motionName.test(memberName(node.arguments?.[0])));
      } else if (ts.isStringLiteralLike(node) || ts.isTemplateHead(node)) {
        found = inlineMotion.test(node.text);
      }
      if (found) {
        const { line } = script.getLineAndCharacterOfPosition(node.getStart(script));
        unexpected.push(`${name}:${line + 1}: ${node.getText(script).split('\n')[0]}`);
      }
      ts.forEachChild(node, visit);
    };
    visit(script);
  }
  expect(unexpected).toEqual([]);
});

it('each shared token has a use outside the style guide', () => {
  const runtime = files.filter(name => /\.(?:ts|tsx|css)$/.test(name) && !/\.test\.|StyleGuideScreen/.test(name));
  const defined = new Set([...css.matchAll(/(--[\w-]+):/g)].map(([, token]) => token));
  const used = new Set(runtime.flatMap(name => [...contents(name).matchAll(/var\((--[\w-]+)|\.setProperty\(['"](--[\w-]+)/g)]
    .map(([, variable, property]) => variable ?? property)));
  expect([...defined].filter(token => !used.has(token))).toEqual([]);
});
