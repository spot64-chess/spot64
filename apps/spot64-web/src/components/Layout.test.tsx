import { cleanup, render, screen } from '@testing-library/react';
import { createRef } from 'react';
import { afterEach, describe, expect, it } from 'vitest';
import { BoardWithPanel, CardRow, Column } from './Layout';
import { Panel } from './Primitives';

afterEach(cleanup);

describe('Layout', () => {
  it('names the page column by its heading', () => {
    render(<Column aria-labelledby="page-title"><h1 id="page-title">Puzzles</h1></Column>);
    expect(screen.getByRole('region', { name: 'Puzzles' })).toHaveClass('working-screen');
  });

  it('lets a card take the whole row and keeps the page’s own classes', () => {
    render(<CardRow className="today-panels">
      <Panel title="Next step" data-span="row"><p>Play now.</p></Panel>
      <Panel title="Latest game"><p>Won against Ana.</p></Panel>
    </CardRow>);
    const row = screen.getByRole('region', { name: 'Next step' }).parentElement!;
    expect(row).toHaveClass('layout-cards', 'today-panels');
    expect(screen.getByRole('region', { name: 'Next step' })).toHaveAttribute('data-span', 'row');
    expect(screen.getByRole('region', { name: 'Latest game' })).not.toHaveAttribute('data-span');
  });

  it('puts the board before its named side panel and passes the ref and region name to the workspace', () => {
    const frame = createRef<HTMLDivElement>();
    render(<BoardWithPanel ref={frame} role="region" aria-label="Puzzle workspace" className="puzzle-round"
      panelLabel="Current puzzle" board={<div data-testid="board" />}>
      <p>Find the best move.</p>
    </BoardWithPanel>);
    const workspace = screen.getByRole('region', { name: 'Puzzle workspace' });
    expect(frame.current).toBe(workspace);
    expect(workspace).toHaveClass('board-workspace', 'layout-board', 'puzzle-round');
    const panel = screen.getByRole('region', { name: 'Current puzzle' });
    expect(panel).toHaveTextContent('Find the best move.');
    expect(screen.getByTestId('board').compareDocumentPosition(panel) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});
