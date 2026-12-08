import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { PromotionPicker, promotionPieces, type PromotionPiece } from './PromotionPicker';
import { savePromotionPicker, type PromotionPickerLayout } from '../boardAppearance';

const STANDARD: readonly PromotionPiece[] = ['q', 'n', 'r', 'b'];

function open(layout: PromotionPickerLayout, square: string, orientation: 'white' | 'black', colour: 'white' | 'black', pieces = STANDARD) {
  savePromotionPicker(layout);
  const onChoose = vi.fn();
  const onCancel = vi.fn();
  const view = render(<><PromotionPicker square={square} orientation={orientation} colour={colour} pieces={pieces} onChoose={onChoose} onCancel={onCancel} />
    <button type="button">Elsewhere</button></>);
  const group = screen.getByRole('group', { name: 'Choose promotion piece' });
  return { view, group, buttons: within(group).getAllByRole('button'), onChoose, onCancel };
}

const names = (buttons: HTMLElement[]) => buttons.map(button => button.getAttribute('aria-label'));

beforeEach(() => { localStorage.clear(); delete document.documentElement.dataset.pieceSet; });
afterEach(() => { savePromotionPicker('vertical'); });

describe('PromotionPicker', () => {
  it.each(['vertical', 'horizontal'] as const)('%s: offers queen, knight, rook and bishop in the player colour and piece set, focusing the queen', layout => {
    document.documentElement.dataset.pieceSet = 'merida';
    const { view, buttons } = open(layout, 'e1', 'white', 'black');
    expect(names(buttons)).toEqual(['Promote to queen', 'Promote to knight', 'Promote to rook', 'Promote to bishop']);
    expect(buttons[0]).toHaveFocus();
    expect([...view.container.querySelectorAll('img')].map(img => img.getAttribute('src')))
      .toEqual(['/pieces/merida/bQ.svg', '/pieces/merida/bN.svg', '/pieces/merida/bR.svg', '/pieces/merida/bB.svg']);
  });

  it.each(['q', 'n', 'r', 'b'] as const)('chooses %s', piece => {
    const { buttons, onChoose, onCancel } = open('horizontal', 'e8', 'white', 'white');
    fireEvent.pointerDown(buttons[STANDARD.indexOf(piece)]);
    fireEvent.click(buttons[STANDARD.indexOf(piece)]);
    expect(onChoose).toHaveBeenCalledExactlyOnceWith(piece);
    expect(onCancel).not.toHaveBeenCalled();
  });

  it.each(['vertical', 'horizontal'] as const)('%s: Escape takes the move back and returns focus; a press elsewhere keeps its focus', layout => {
    const first = open(layout, 'e8', 'white', 'white');
    fireEvent.keyDown(first.buttons[2], { key: 'Escape' });
    expect(first.onCancel).toHaveBeenCalledExactlyOnceWith(true);
    first.view.unmount();
    const second = open(layout, 'e8', 'white', 'white');
    expect(fireEvent.pointerDown(screen.getByRole('button', { name: 'Elsewhere' }))).toBe(true);
    expect(second.onCancel).toHaveBeenCalledExactlyOnceWith(false);
    expect(second.onChoose).not.toHaveBeenCalled();
  });

  it.each(['vertical', 'horizontal'] as const)('%s: a press on the board takes the move back and reaches nothing under the picker', layout => {
    const { view, onCancel } = open(layout, 'e8', 'white', 'white');
    expect(fireEvent.pointerDown(view.container.querySelector('.promotion-layer__shade')!)).toBe(false);
    expect(onCancel).toHaveBeenCalledExactlyOnceWith(false);
  });

  it('vertical: runs up the file from the bottom edge, with Up to the next piece', () => {
    const { group, buttons } = open('vertical', 'h8', 'black', 'white');
    // Black at the bottom puts the h-file on the left and rank 8 at the bottom.
    expect(group).toHaveClass('promotion-picker--from-bottom');
    expect(group).toHaveStyle({ left: '0%', height: '50%' });
    fireEvent.keyDown(buttons[0], { key: 'ArrowUp' });
    expect(buttons[1]).toHaveFocus();
    fireEvent.keyDown(buttons[1], { key: 'ArrowDown' });
    expect(buttons[0]).toHaveFocus();
    fireEvent.keyDown(buttons[0], { key: 'ArrowDown' });
    expect(buttons[0]).toHaveFocus();
  });

  it('vertical: runs down the file from the top edge, with Down to the next piece', () => {
    const { group, buttons } = open('vertical', 'c1', 'black', 'black');
    expect(group).toHaveClass('promotion-picker--from-top');
    expect(group).toHaveStyle({ left: '62.5%' });
    fireEvent.keyDown(buttons[0], { key: 'ArrowDown' });
    fireEvent.keyDown(buttons[1], { key: 'ArrowDown' });
    fireEvent.keyDown(buttons[2], { key: 'ArrowDown' });
    fireEvent.keyDown(buttons[3], { key: 'ArrowDown' });
    expect(buttons[3]).toHaveFocus();
    fireEvent.keyDown(buttons[3], { key: 'ArrowRight' });
    expect(buttons[3]).toHaveFocus();
  });

  it('horizontal: moves along the row with Left and Right only', () => {
    const { group, buttons } = open('horizontal', 'a8', 'white', 'white');
    expect(group).toHaveClass('promotion-picker--horizontal');
    fireEvent.keyDown(buttons[0], { key: 'ArrowRight' });
    fireEvent.keyDown(buttons[1], { key: 'ArrowRight' });
    expect(buttons[2]).toHaveFocus();
    fireEvent.keyDown(buttons[2], { key: 'ArrowDown' });
    expect(buttons[2]).toHaveFocus();
    fireEvent.keyDown(buttons[2], { key: 'ArrowLeft' });
    expect(buttons[1]).toHaveFocus();
  });

  it('sizes to the legal pieces, queen first, such as a king in Antichess', () => {
    const pieces = promotionPieces(['k', 'b', 'n', 'r', 'q']);
    expect(pieces).toEqual(['q', 'n', 'r', 'b', 'k']);
    const { group, buttons } = open('vertical', 'b8', 'white', 'white', pieces);
    expect(names(buttons).at(-1)).toBe('Promote to king');
    expect(group).toHaveStyle({ height: '62.5%' });
  });
});
