import type { ComponentPropsWithRef, HTMLAttributes, ReactNode } from 'react';
import { Panel } from './Primitives';
// The .board-workspace grid lives with the board; BoardWithPanel needs it even before a board loads.
import './Board.css';
import './Layout.css';

/** The page layouts every screen builds on (docs/ui-standard.md#building-blocks). */

export type ColumnProps = HTMLAttributes<HTMLElement>;

/** A page of sections in one column: its heading, then panels and boards one below the other. */
export function Column({ className = '', ...props }: ColumnProps) {
  return <section {...props} className={`working-screen ${className}`.trim()} />;
}

export type CardRowProps = HTMLAttributes<HTMLDivElement>;

/**
 * Cards two to a row that end level with each other; one column on phones. A card that has no
 * neighbour, or would end far above it, takes the whole row with `data-span="row"`.
 */
export function CardRow({ className = '', ...props }: CardRowProps) {
  return <div {...props} className={`layout-cards ${className}`.trim()} />;
}

export type BoardWithPanelProps = Omit<ComponentPropsWithRef<'div'>, 'children'> & {
  board: ReactNode;
  /** The side panel's accessible name. */
  panelLabel: string;
  /** The side panel's content. */
  children: ReactNode;
};

/**
 * A board with its side panel: beside the board from 960 px, where the panel ends with the board
 * (content at the top), and below it on narrower windows.
 */
export function BoardWithPanel({ board, panelLabel, children, className = '', ...props }: BoardWithPanelProps) {
  return <div {...props} className={`board-workspace layout-board ${className}`.trim()}>
    <div className="board-workspace__board">{board}</div>
    <Panel className="board-workspace__side working-controls" aria-label={panelLabel}>{children}</Panel>
  </div>;
}
