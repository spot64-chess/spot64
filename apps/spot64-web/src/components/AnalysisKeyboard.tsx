import { useRef, useState } from 'react';
import { Dialog } from './Primitives';
import { useShortcuts } from './useShortcuts';

export function useAnalysisControls(onEngine: () => void, hidden = false, retrying = false) {
  const desk = useRef<HTMLDivElement>(null);
  const [flipped, setFlipped] = useState(false);
  const flip = () => setFlipped(value => !value);
  const shortcuts = useShortcuts([
    { key: 'f', run: flip, disabled: hidden },
    { key: 'e', run: onEngine, disabled: hidden || retrying },
    { key: '/', run: () => desk.current?.querySelector<HTMLElement>('[aria-label="Type a move"]')?.click(), disabled: hidden },
  ]);
  return { desk, flipped, flip, ...shortcuts };
}

export function AnalysisKeyboard({ onClose, enabled, onChange }: { onClose: () => void; enabled: boolean; onChange: (on: boolean) => void }) {
  return <Dialog open onClose={onClose} title="Keyboard" className="analysis-keyboard">
    <dl>
      <div><dt><kbd>←</kbd> <kbd>→</kbd></dt><dd>Previous and next move</dd></div>
      <div><dt><kbd>Home</kbd> <kbd>End</kbd></dt><dd>Start and end of the line</dd></div>
      <div><dt>Scroll over the board</dt><dd>Previous and next move</dd></div>
      <div><dt><kbd>↓</kbd> <kbd>↑</kbd></dt><dd>Into and out of a variation</dd></div>
      {enabled && <>
        <div><dt><kbd>F</kbd></dt><dd>Flip the board</dd></div>
        <div><dt><kbd>E</kbd></dt><dd>Switch the engine on or off</dd></div>
        <div><dt><kbd>/</kbd></dt><dd>Type a move</dd></div>
      </>}
    </dl>
    <label><input type="checkbox" checked={enabled} onChange={event => onChange(event.target.checked)} /> Single-key shortcuts</label>
  </Dialog>;
}
