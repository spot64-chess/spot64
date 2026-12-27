import { useState } from 'react';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { SettingsScreen } from './SettingsScreen';
import { initializeAppearance } from '../appearance';
import { Button, Dialog, EmptyState, Field, ListRow, Panel, ProgressBar, SegmentedControl, StatusLine } from './Primitives';
import { boardAnimation, BOARD_THEME_OPTIONS, initializeBoardAppearance, PIECE_SET_OPTIONS } from '../boardAppearance';
import { saveBoardSounds } from '../boardSounds';
import { ApiClient } from '../api/client';

beforeEach(() => {
  localStorage.clear();
  saveBoardSounds(true);
  delete document.documentElement.dataset.appearance;
  delete document.documentElement.dataset.pieceSet;
  delete document.documentElement.dataset.boardTheme;
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  delete document.documentElement.dataset.appearance;
  delete document.documentElement.dataset.pieceSet;
  delete document.documentElement.dataset.boardTheme;
});

function openChoice(choice: 'piece set' | 'board palette') {
  fireEvent.click(screen.getByRole('button', { name: new RegExp(`change ${choice}`, 'i') }));
}

function closeChoice() {
  fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
}

describe('Settings', () => {
  it('persists a move sound mute and restores it when reopened', () => {
    const view = render(<SettingsScreen />);
    const toggle = screen.getByRole('checkbox', { name: 'Move sounds' });
    expect(toggle).toBeChecked();
    fireEvent.click(toggle);
    expect(toggle).not.toBeChecked();
    expect(localStorage.getItem('spot64-board-sounds')).toBe('false');
    view.unmount();
    render(<SettingsScreen />);
    expect(screen.getByRole('checkbox', { name: 'Move sounds' })).not.toBeChecked();
  });

  it('turns sliding off and on again, also for a player who turned it off in an earlier version', () => {
    localStorage.setItem('spot64-board-glide', 'off');
    render(<SettingsScreen />);
    const slide = screen.getByRole('checkbox', { name: 'Slide pieces' });
    expect(slide).not.toBeChecked();
    fireEvent.click(slide);
    expect(boardAnimation().enabled).toBe(true);
    fireEvent.click(slide);
    expect(boardAnimation().enabled).toBe(false);
  });

  it('offers the tone of the coach only while the coach is on, and keeps the choice', () => {
    const view = render(<SettingsScreen />);
    expect(screen.queryByRole('combobox', { name: 'Tone of the coach' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('checkbox', { name: 'Experimental coach' }));
    const tone = screen.getByRole('combobox', { name: 'Tone of the coach' });
    expect(tone).toHaveValue('serious');
    fireEvent.change(tone, { target: { value: 'child' } });
    view.unmount();
    render(<SettingsScreen />);
    expect(screen.getByRole('combobox', { name: 'Tone of the coach' })).toHaveValue('child');
    fireEvent.click(screen.getByRole('checkbox', { name: 'Experimental coach' }));
    expect(screen.queryByRole('combobox', { name: 'Tone of the coach' })).not.toBeInTheDocument();
  });

  it('keeps a session mute and explains when storage cannot save it', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('Storage blocked'); });
    render(<SettingsScreen />);
    fireEvent.click(screen.getByRole('checkbox', { name: 'Move sounds' }));
    expect(screen.getByRole('checkbox', { name: 'Move sounds' })).not.toBeChecked();
    expect(screen.getByRole('alert')).toHaveTextContent('This choice lasts until you close Spot64.');
  });

  it('shows four groups and one licence link without a player identity', () => {
    render(<SettingsScreen />);
    expect(screen.getByRole('heading', { level: 1, name: 'Settings' })).toBeInTheDocument();
    expect(screen.getAllByRole('heading', { level: 2 }).map(heading => heading.textContent)).toEqual(['Board', 'Downloads', 'You', 'About']);
    expect(screen.queryByRole('navigation', { name: 'Settings sections' })).not.toBeInTheDocument();
    expect(screen.queryByRole('combobox', { name: 'Jump to' })).not.toBeInTheDocument();
    const about = within(screen.getByRole('region', { name: 'About' }));
    expect(about.getByRole('link', { name: 'Read licences and board standards' })).toHaveAttribute('href', '/licenses.html');
    expect(about.queryByRole('link', { name: 'Inter licence' })).not.toBeInTheDocument();
    expect(within(screen.getByRole('region', { name: 'Board' })).getByRole('radio', { name: 'System' })).toBeChecked();
    fireEvent.click(screen.getByRole('button', { name: 'Edit name' }));
    expect(within(screen.getByRole('dialog', { name: 'Your name' })).queryByRole('textbox')).not.toBeInTheDocument();
  });

  it('loads and saves the existing player name, including the confirmed value on reopen', async () => {
    localStorage.setItem('spot64_player_id', 'player-1');
    const read = vi.spyOn(ApiClient, 'getPlayerProfile').mockResolvedValue({ player_id: 'player-1', rating: 1500, display_name: 'Alice' });
    const save = vi.spyOn(ApiClient, 'updatePlayerDisplayName').mockResolvedValue({ player_id: 'player-1', rating: 1500, display_name: 'Alicia' });
    const view = render(<SettingsScreen />);
    fireEvent.click(screen.getByRole('button', { name: 'Edit name' }));
    const panel = within(screen.getByRole('dialog', { name: 'Your name' }));
    const input = await panel.findByRole('textbox', { name: 'Display name' });
    expect(input).toHaveValue('Alice');
    const button = panel.getByRole('button', { name: 'Save' });
    expect(button).toBeDisabled();
    fireEvent.change(input, { target: { value: '  Alicia  ' } });
    fireEvent.click(button);
    expect(await panel.findByText('Display name saved.')).toBeInTheDocument();
    expect(save).toHaveBeenCalledExactlyOnceWith('player-1', 'Alicia');
    expect(input).toHaveValue('Alicia');
    expect(button).toBeDisabled();
    read.mockResolvedValue({ player_id: 'player-1', rating: 1500, display_name: 'Alicia' });
    view.unmount();
    render(<SettingsScreen />);
    fireEvent.click(screen.getByRole('button', { name: 'Edit name' }));
    expect(await within(screen.getByRole('dialog', { name: 'Your name' })).findByRole('textbox')).toHaveValue('Alicia');
  });

  it.each([['x', 128], ['😀', 100]] as const)('validates display names by code point and retains the edit on failure: %s', async (character, validLength) => {
    localStorage.setItem('spot64_player_id', 'player-1');
    vi.spyOn(ApiClient, 'getPlayerProfile').mockResolvedValue({ player_id: 'player-1', rating: 1500, display_name: 'Alice' });
    const save = vi.spyOn(ApiClient, 'updatePlayerDisplayName').mockRejectedValueOnce(new Error('Connection lost'))
      .mockResolvedValueOnce({ player_id: 'player-1', rating: 1500, display_name: character.repeat(validLength) });
    render(<SettingsScreen />);
    fireEvent.click(screen.getByRole('button', { name: 'Edit name' }));
    const panel = within(screen.getByRole('dialog', { name: 'Your name' }));
    const input = await panel.findByRole('textbox', { name: 'Display name' });
    expect(input).not.toHaveAttribute('maxlength');
    expect(input).toHaveAccessibleDescription('Optional. Leave blank to use no name.');
    const button = panel.getByRole('button', { name: 'Save' });
    fireEvent.change(input, { target: { value: '  ' } });
    expect(button).toBeEnabled();
    fireEvent.change(input, { target: { value: character.repeat(129) } });
    expect(panel.getByRole('alert')).toHaveTextContent('Enter at most 128 characters.');
    expect(button).toBeDisabled();
    expect(save).not.toHaveBeenCalled();
    fireEvent.change(input, { target: { value: character.repeat(validLength) } });
    expect(button).toBeEnabled();
    fireEvent.click(button);
    expect(await panel.findByRole('alert')).toHaveTextContent('Could not confirm your display name was saved.');
    expect(input).toHaveValue(character.repeat(validLength));
    expect(button).toBeEnabled();
    fireEvent.click(button);
    expect(await panel.findByText('Display name saved.')).toBeInTheDocument();
    expect(save).toHaveBeenLastCalledWith('player-1', character.repeat(validLength));
  });

  it.each(['system', 'light', 'dark'] as const)('initializes the saved %s appearance before a screen opens', (appearance) => {
    localStorage.setItem('spot64-appearance', appearance);
    expect(initializeAppearance()).toBe(appearance);
    expect(document.documentElement.dataset.appearance).toBe(appearance);
    render(<SettingsScreen />);
    expect(screen.getByRole('radio', { name: new RegExp(`^${appearance}$`, 'i') })).toBeChecked();
  });

  it('applies and persists each choice and restores the selection when reopened', () => {
    const first = render(<SettingsScreen />);
    for (const [name, value] of [['Dark', 'dark'], ['Light', 'light'], ['System', 'system']]) {
      fireEvent.click(screen.getByRole('radio', { name }));
      expect(screen.getByRole('radio', { name })).toBeChecked();
      expect(localStorage.getItem('spot64-appearance')).toBe(value);
      expect(document.documentElement.dataset.appearance).toBe(value);
    }
    fireEvent.click(screen.getByRole('radio', { name: 'Dark' }));
    first.unmount();
    initializeAppearance();
    render(<SettingsScreen />);
    expect(screen.getByRole('radio', { name: 'Dark' })).toBeChecked();
  });

  it('uses System for an invalid saved value without requiring matchMedia', () => {
    localStorage.setItem('spot64-appearance', 'invalid');
    vi.stubGlobal('matchMedia', undefined);
    expect(initializeAppearance()).toBe('system');
    expect(document.documentElement.dataset.appearance).toBe('system');
  });

  it('still initializes and changes appearance when storage is unavailable', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('Storage blocked'); });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('Storage blocked'); });
    vi.stubGlobal('matchMedia', undefined);
    expect(initializeAppearance()).toBe('system');
    render(<SettingsScreen />);
    fireEvent.click(screen.getByRole('radio', { name: 'Dark' }));
    expect(screen.getByRole('radio', { name: 'Dark' })).toBeChecked();
    expect(document.documentElement.dataset.appearance).toBe('dark');
    expect(screen.getByRole('alert')).toHaveTextContent('This choice lasts until you close Spot64.');
  });
});

const lastPieceSet = PIECE_SET_OPTIONS[PIECE_SET_OPTIONS.length - 1];
const lastBoardTheme = BOARD_THEME_OPTIONS[BOARD_THEME_OPTIONS.length - 1];
const MATERIAL_BOARDS = BOARD_THEME_OPTIONS.filter((option) => option.material !== 'flat');

describe('Piece sets', () => {
  it('shows the classic set first in one group of named picture tiles', () => {
    initializeBoardAppearance();
    render(<SettingsScreen />);
    openChoice('piece set');
    const pieces = within(screen.getByRole('dialog', { name: 'Piece set' })).getByRole('group', { name: 'Piece set' });
    expect(within(pieces).queryByRole('group')).not.toBeInTheDocument();
    expect(within(pieces).getAllByRole('radio')[0]).toBe(within(pieces).getByRole('radio', { name: 'Classic Staunton', checked: true }));
    for (const { label } of PIECE_SET_OPTIONS) {
      const tile = within(pieces).getByRole('radio', { name: label }).closest('label');
      expect(tile).toHaveAttribute('title', label);
      expect(tile?.textContent).toBe('');
    }
  });

  it('keeps one selection when changing the piece set', () => {
    initializeBoardAppearance();
    render(<SettingsScreen />);
    openChoice('piece set');
    fireEvent.click(screen.getByRole('radio', { name: 'Spatial' }));
    fireEvent.click(screen.getByRole('radio', { name: 'mpchess' }));
    const pieceSets = screen.getByRole('dialog', { name: 'Piece set' });
    expect(within(pieceSets).getAllByRole('radio', { checked: true })).toEqual([screen.getByRole('radio', { name: 'mpchess' })]);
    expect(localStorage.getItem('spot64-piece-set')).toBe('mpchess');
  });

  it.each(PIECE_SET_OPTIONS.map(({ value, label }) => [value, label] as const))('keeps a saved %s choice at startup', (value, label) => {
    localStorage.setItem('spot64-piece-set', value);
    expect(initializeBoardAppearance().pieceSet).toBe(value);
    render(<SettingsScreen />);
    openChoice('piece set');
    expect(screen.getByRole('radio', { name: label })).toBeChecked();
  });
});

describe('Material boards', () => {
  it('shows walnut and maple first in one group of named swatches', () => {
    initializeBoardAppearance();
    render(<SettingsScreen />);
    openChoice('board palette');
    const boards = within(screen.getByRole('dialog', { name: 'Board palette' })).getByRole('group', { name: 'Board palette' });
    expect(within(boards).queryByRole('group')).not.toBeInTheDocument();
    expect(within(boards).getAllByRole('radio')[0]).toBe(within(boards).getByRole('radio', { name: 'Walnut and maple', checked: true }));
    for (const { label } of BOARD_THEME_OPTIONS) {
      const tile = within(boards).getByRole('radio', { name: label }).closest('label');
      expect(tile).toHaveAttribute('title', label);
      expect(tile?.textContent).toBe('');
    }
  });

  it('shows each selected material in the preview right away', () => {
    const { container } = render(<SettingsScreen />);
    openChoice('board palette');
    for (const [label, value] of [['Ebony and boxwood', 'ebony-boxwood'], ['Sage', 'sage'], ['Grey and blue granite', 'granite']]) {
      const radio = screen.getByRole('radio', { name: label });
      fireEvent.click(radio);
      expect(within(screen.getByRole('dialog', { name: 'Board palette' })).getAllByRole('radio', { checked: true })).toEqual([radio]);
      expect(container.querySelector('.board-picture__squares')).toHaveAttribute('data-board-theme', value);
    }
  });

  it.each(MATERIAL_BOARDS.map(({ value, label }) => [value, label] as const))('saves %s and restores it at startup', (value, label) => {
    localStorage.setItem('spot64-board-theme', 'green');
    localStorage.setItem('spot64-piece-set', 'cburnett');
    const view = render(<SettingsScreen />);
    openChoice('board palette');
    fireEvent.click(screen.getByRole('radio', { name: label }));
    expect(localStorage.getItem('spot64-board-theme')).toBe(value);
    expect(document.documentElement.dataset.boardTheme).toBe(value);
    view.unmount();
    delete document.documentElement.dataset.boardTheme;
    expect(initializeBoardAppearance()).toEqual({ pieceSet: 'cburnett', boardTheme: value });
    render(<SettingsScreen />);
    openChoice('board palette');
    expect(screen.getByRole('radio', { name: label })).toBeChecked();
  });

  it('keeps earlier saved palettes unchanged', () => {
    for (const { value, label } of BOARD_THEME_OPTIONS.filter((option) => option.material === 'flat')) {
      localStorage.setItem('spot64-board-theme', value);
      expect(initializeBoardAppearance().boardTheme).toBe(value);
      const view = render(<SettingsScreen />);
      openChoice('board palette');
      expect(screen.getByRole('radio', { name: label })).toBeChecked();
      view.unmount();
    }
  });
});

describe('Independent board preferences', () => {
  it('persists every piece set and palette without changing the app appearance', () => {
    localStorage.setItem('spot64-appearance', 'dark');
    initializeAppearance();
    const view = render(<SettingsScreen />);
    // The loops find each radio by its value: 40 accessible-name queries over the whole
    // screen took 1.3-6 s of vitest's 5 s budget. Names are checked by getByRole below.
    const radio = (value: string) =>
      view.container.querySelector<HTMLInputElement>(`.settings-picker input[type="radio"][value="${value}"]`)!;
    openChoice('board palette');
    fireEvent.click(screen.getByRole('radio', { name: 'Classic green' }));
    closeChoice();
    openChoice('piece set');
    for (const { value: pieceSet } of PIECE_SET_OPTIONS) {
      fireEvent.click(radio(pieceSet));
      expect(localStorage.getItem('spot64-piece-set')).toBe(pieceSet);
      expect(document.documentElement.dataset.pieceSet).toBe(pieceSet);
      expect(document.documentElement.dataset.boardTheme).toBe('green-classic');
      expect(document.documentElement.dataset.appearance).toBe('dark');
    }
    closeChoice();
    openChoice('board palette');
    for (const { value: boardTheme } of BOARD_THEME_OPTIONS) {
      fireEvent.click(radio(boardTheme));
      expect(localStorage.getItem('spot64-board-theme')).toBe(boardTheme);
      expect(document.documentElement.dataset.boardTheme).toBe(boardTheme);
      expect(document.documentElement.dataset.pieceSet).toBe(lastPieceSet.value);
      expect(document.documentElement.dataset.appearance).toBe('dark');
    }
    closeChoice();
    fireEvent.click(screen.getByRole('radio', { name: 'Light' }));
    expect(document.documentElement.dataset.pieceSet).toBe(lastPieceSet.value);
    expect(document.documentElement.dataset.boardTheme).toBe(lastBoardTheme.value);
    view.unmount();
    expect(initializeBoardAppearance()).toEqual({ pieceSet: lastPieceSet.value, boardTheme: lastBoardTheme.value });
    render(<SettingsScreen />);
    openChoice('piece set');
    expect(screen.getByRole('radio', { name: lastPieceSet.label })).toBeChecked();
    closeChoice();
    openChoice('board palette');
    expect(screen.getByRole('radio', { name: lastBoardTheme.label })).toBeChecked();
    closeChoice();
    expect(screen.getByRole('radio', { name: 'Light' })).toBeChecked();
  });

  it.each([
    [null, null, 'cburnett', 'walnut-maple', 'Classic Staunton', 'Walnut and maple'],
    ['untrusted', 'untrusted', 'cburnett', 'walnut-maple', 'Classic Staunton', 'Walnut and maple'],
    ['satin-wood', 'green', 'satin-wood', 'green', 'Satin Wood Staunton', 'Green and buff'],
    ['sophia', 'green', 'sophia', 'green', 'Sophia (GNOME Chess)', 'Green and buff'],
    ['firi', null, 'firi', 'walnut-maple', 'Firi', 'Walnut and maple'],
    [null, 'graphite', 'wood', 'graphite', 'Wooden Staunton', 'Graphite'],
    ['wood', 'walnut-maple', 'wood', 'walnut-maple', 'Wooden Staunton', 'Walnut and maple'],
  ] as const)('preserves the board appearance with saved pieces %s and palette %s', (savedPiece, savedBoard, pieceSet, boardTheme, pieceLabel, boardLabel) => {
    if (savedPiece !== null) localStorage.setItem('spot64-piece-set', savedPiece);
    if (savedBoard !== null) localStorage.setItem('spot64-board-theme', savedBoard);
    expect(initializeBoardAppearance()).toEqual({ pieceSet, boardTheme });
    render(<SettingsScreen />);
    expect(screen.getByRole('button', { name: `${pieceLabel} — change piece set` })).toBeVisible();
    expect(screen.getByRole('button', { name: `${boardLabel} — change board palette` })).toBeVisible();
    expect(localStorage.getItem('spot64-piece-set')).toBe(savedPiece);
    expect(localStorage.getItem('spot64-board-theme')).toBe(savedBoard);
  });

  it.each(['california', 'maestro', 'staunty'])('shows the default set for a saved %s choice and keeps the board', (removed) => {
    localStorage.setItem('spot64-piece-set', removed);
    // Without a saved board, the player had the one that a saved set of an older installation gets.
    expect(initializeBoardAppearance()).toEqual({ pieceSet: 'cburnett', boardTheme: 'walnut-maple' });
    localStorage.setItem('spot64-board-theme', 'slate');
    expect(initializeBoardAppearance()).toEqual({ pieceSet: 'cburnett', boardTheme: 'slate' });
    render(<SettingsScreen />);
    expect(screen.getByRole('button', { name: 'Slate — change board palette' })).toBeVisible();
    openChoice('piece set');
    expect(screen.getByRole('radio', { name: 'Classic Staunton' })).toBeChecked();
    expect(screen.queryByRole('radio', { name: new RegExp(removed, 'i') })).not.toBeInTheDocument();
  });

  it.each([
    ['Firi', 'firi', 'walnut-maple'],
    ['Graphite', 'cburnett', 'graphite'],
  ])('changes only %s for a player whose saved set was removed', (label, pieceSet, boardTheme) => {
    localStorage.setItem('spot64-piece-set', 'maestro');
    initializeBoardAppearance();
    render(<SettingsScreen />);
    openChoice(pieceSet === 'firi' ? 'piece set' : 'board palette');
    fireEvent.click(screen.getByRole('radio', { name: label }));
    expect(initializeBoardAppearance()).toEqual({ pieceSet, boardTheme });
  });

  it.each([
    ['Firi', 'firi', 'walnut-maple'],
    ['Graphite', 'cburnett', 'graphite'],
  ])('keeps a new player’s other default after saving %s', (label, pieceSet, boardTheme) => {
    const view = render(<SettingsScreen />);
    openChoice(pieceSet === 'firi' ? 'piece set' : 'board palette');
    fireEvent.click(screen.getByRole('radio', { name: label }));
    expect(localStorage.getItem('spot64-piece-set')).toBe(pieceSet);
    expect(localStorage.getItem('spot64-board-theme')).toBe(boardTheme);
    view.unmount();
    expect(initializeBoardAppearance()).toEqual({ pieceSet, boardTheme });
  });

  it('does not leave a half-saved default if a new player’s first choice fails to save', () => {
    const original = Storage.prototype.setItem;
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, key, value) {
      if (key === 'spot64-piece-set') throw new Error('Storage full');
      original.call(this, key, value);
    });
    const view = render(<SettingsScreen />);
    openChoice('piece set');
    fireEvent.click(screen.getByRole('radio', { name: 'Firi' }));
    expect(screen.getByRole('radio', { name: 'Firi' })).toBeChecked();
    expect(within(screen.getByRole('dialog')).getByRole('alert')).toHaveTextContent('This choice lasts until you close Spot64.');
    expect(localStorage.getItem('spot64-piece-set')).toBeNull();
    expect(localStorage.getItem('spot64-board-theme')).toBeNull();
    view.unmount();
    expect(initializeBoardAppearance()).toEqual({ pieceSet: 'cburnett', boardTheme: 'walnut-maple' });
  });

  it('validates each saved choice independently at startup', () => {
    localStorage.setItem('spot64-piece-set', 'untrusted');
    localStorage.setItem('spot64-board-theme', 'walnut');
    expect(initializeBoardAppearance()).toEqual({ pieceSet: 'wood', boardTheme: 'walnut' });
    expect(document.documentElement.dataset.pieceSet).toBe('wood');
    expect(document.documentElement.dataset.boardTheme).toBe('walnut');
    localStorage.setItem('spot64-piece-set', 'firi');
    localStorage.setItem('spot64-board-theme', 'untrusted');
    expect(initializeBoardAppearance()).toEqual({ pieceSet: 'firi', boardTheme: 'walnut-maple' });
    for (const kept of ['slate', 'sage', 'graphite'] as const) {
      localStorage.setItem('spot64-board-theme', kept);
      expect(initializeBoardAppearance()).toEqual({ pieceSet: 'firi', boardTheme: kept });
    }
  });

  it.each([
    ['piece set', 'Firi', 'firi', 'pieceSet', 'spot64-piece-set', 'spatial', 'Spatial'],
    ['piece set', 'Firi', 'firi', 'pieceSet', 'spot64-piece-set', null, 'Classic Staunton'],
    ['board palette', 'Classic green', 'green-classic', 'boardTheme', 'spot64-board-theme', 'walnut', 'Walnut'],
    ['board palette', 'Classic green', 'green-classic', 'boardTheme', 'spot64-board-theme', null, 'Walnut and maple'],
  ] as const)('keeps %s %s across remounts when saving fails (case %#)', (_preference, choice, value, datasetKey, storageKey, savedValue, savedChoice) => {
    if (savedValue !== null) localStorage.setItem(storageKey, savedValue);
    initializeBoardAppearance();
    const first = render(<SettingsScreen />);
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('Storage blocked'); });

    openChoice(_preference);
    fireEvent.click(screen.getByRole('radio', { name: choice }));
    expect(within(screen.getByRole('dialog')).getByRole('alert')).toHaveTextContent('This choice lasts until you close Spot64.');
    expect(document.documentElement.dataset[datasetKey]).toBe(value);
    expect(localStorage.getItem(storageKey)).toBe(savedValue);

    first.unmount();
    const reopened = render(<SettingsScreen />);
    expect(document.documentElement.dataset[datasetKey]).toBe(value);
    openChoice(_preference);
    expect(screen.getByRole('radio', { name: choice })).toBeChecked();
    expect(screen.getByRole('radio', { name: savedChoice })).not.toBeChecked();

    reopened.unmount();
    // Startup must read saved/default values instead of the outgoing session.
    initializeBoardAppearance();
    render(<SettingsScreen />);
    openChoice(_preference);
    expect(screen.getByRole('radio', { name: savedChoice })).toBeChecked();
    expect(document.documentElement.dataset[datasetKey]).toBe(savedValue ?? (datasetKey === 'pieceSet' ? 'cburnett' : 'walnut-maple'));
  });

  it('keeps session choices and separate error states when persistence is blocked', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('Storage blocked'); });
    const save = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('Storage blocked'); });
    expect(initializeBoardAppearance()).toEqual({ pieceSet: 'cburnett', boardTheme: 'walnut-maple' });
    render(<SettingsScreen />);
    openChoice('piece set');
    fireEvent.click(screen.getByRole('radio', { name: 'Firi' }));
    closeChoice();
    openChoice('board palette');
    fireEvent.click(screen.getByRole('radio', { name: 'Classic green' }));
    closeChoice();
    expect(document.documentElement.dataset.pieceSet).toBe('firi');
    expect(document.documentElement.dataset.boardTheme).toBe('green-classic');
    expect(screen.getAllByRole('alert')).toHaveLength(2);
    save.mockImplementation(() => undefined);
    openChoice('piece set');
    fireEvent.click(screen.getByRole('radio', { name: 'Spatial' }));
    closeChoice();
    expect(screen.getByRole('alert')).toHaveTextContent('This choice lasts until you close Spot64.');
    openChoice('board palette');
    fireEvent.click(screen.getByRole('radio', { name: 'Green and buff' }));
    closeChoice();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});

describe('Identity primitives', () => {
  it('provides named primary and secondary buttons without implicit form submission', () => {
    const onClick = vi.fn();
    render(<><Button variant="primary" onClick={onClick}>Save changes</Button><Button>Cancel changes</Button></>);
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    expect(onClick).toHaveBeenCalledOnce();
    expect(screen.getByRole('button', { name: 'Cancel changes' })).toHaveAttribute('type', 'button');
  });

  it('names panels and associates field labels, hints and errors', () => {
    render(<Panel title="Player"><Field label="Display name" hint="Use a name you recognise." error="Enter a display name." /></Panel>);
    const panel = screen.getByRole('region', { name: 'Player' });
    const input = within(panel).getByRole('textbox', { name: 'Display name' });
    expect(input).toHaveAccessibleDescription('Use a name you recognise. Enter a display name.');
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(within(panel).getByRole('alert')).toHaveTextContent('Enter a display name.');
  });

  it('uses native radio selection and honours disabled options', () => {
    function Choice() {
      const [value, setValue] = useState('first');
      return <SegmentedControl label="Study mode" value={value} onChange={setValue} options={[
        { value: 'first', label: 'Guided' },
        { value: 'second', label: 'Independent' },
        { value: 'third', label: 'Unavailable', disabled: true },
      ]} />;
    }
    render(<Choice />);
    const group = screen.getByRole('group', { name: 'Study mode' });
    fireEvent.click(within(group).getByRole('radio', { name: 'Independent' }));
    expect(within(group).getByRole('radio', { name: 'Independent' })).toBeChecked();
    expect(within(group).getByRole('radio', { name: 'Guided' })).not.toBeChecked();
    expect(within(group).getByRole('radio', { name: 'Unavailable' })).toBeDisabled();
  });

  it('names progress and distinguishes known progress from an unknown total', () => {
    const view = render(<ProgressBar label="Import puzzles" value={25} />);
    expect(screen.getByRole('progressbar', { name: 'Import puzzles' })).toHaveAttribute('value', '25');
    expect(screen.getByRole('progressbar', { name: 'Import puzzles' })).toHaveAttribute('aria-valuetext', '25%');
    view.rerender(<ProgressBar label="Download puzzles" />);
    expect(screen.getByRole('progressbar', { name: 'Download puzzles' })).not.toHaveAttribute('value');
    expect(screen.getByRole('progressbar', { name: 'Download puzzles' })).toHaveAttribute('aria-valuetext', 'In progress');
  });

  it('announces status changes and errors with words, not colour alone', () => {
    const view = render(<StatusLine>Import complete</StatusLine>);
    expect(screen.getByRole('status')).toHaveTextContent('Import complete');
    view.rerender(<StatusLine kind="error">Import failed</StatusLine>);
    expect(screen.getByRole('alert')).toHaveTextContent('Error: Import failed');
  });

  it('renders semantic list rows and actionable empty states', () => {
    render(<><ul aria-label="Games"><ListRow label="First game" description="Ready to review" trailing={<Button>Review game</Button>} /></ul><EmptyState title="No lessons yet" action={<Button>Play a game</Button>}><p>Play a game to find a position to practise.</p></EmptyState></>);
    expect(within(screen.getByRole('list', { name: 'Games' })).getAllByRole('listitem')).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'Review game' })).toBeInTheDocument();
    expect(within(screen.getByRole('region', { name: 'No lessons yet' })).getByRole('button', { name: 'Play a game' })).toBeInTheDocument();
  });

  it('opens a named native modal and supports Escape and its close control', () => {
    const prototype = HTMLDialogElement.prototype;
    const showModalDescriptor = Object.getOwnPropertyDescriptor(prototype, 'showModal');
    const closeDescriptor = Object.getOwnPropertyDescriptor(prototype, 'close');
    const showModal = vi.fn(function (this: HTMLDialogElement) { this.open = true; });
    const close = vi.fn(function (this: HTMLDialogElement) { this.open = false; });
    Object.defineProperty(prototype, 'showModal', { configurable: true, value: showModal });
    Object.defineProperty(prototype, 'close', { configurable: true, value: close });
    function Details() {
      const [open, setOpen] = useState(true);
      return <><Button onClick={() => setOpen(true)}>Open details</Button><Dialog open={open} onClose={() => setOpen(false)} title="Game details" description="Review this game before continuing."><p>Your game is saved locally.</p></Dialog></>;
    }
    try {
      render(<Details />);
      const dialog = screen.getByRole('dialog', { name: 'Game details' });
      expect(dialog).toHaveAccessibleDescription('Review this game before continuing.');
      expect(showModal).toHaveBeenCalledOnce();
      fireEvent(dialog, new Event('cancel', { cancelable: true }));
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(close).toHaveBeenCalledOnce();
      fireEvent.click(screen.getByRole('button', { name: 'Open details' }));
      fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    } finally {
      cleanup();
      if (showModalDescriptor) Object.defineProperty(prototype, 'showModal', showModalDescriptor);
      else Reflect.deleteProperty(prototype, 'showModal');
      if (closeDescriptor) Object.defineProperty(prototype, 'close', closeDescriptor);
      else Reflect.deleteProperty(prototype, 'close');
    }
  });
});
