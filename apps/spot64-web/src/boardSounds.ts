export type BoardSound = 'move' | 'capture' | 'check' | 'end';
const STORAGE_KEY = 'spot64-board-sounds';
let sessionPreference: boolean | undefined;
let context: AudioContext | undefined;
let initialized = false;

export function readBoardSounds(): boolean {
  if (sessionPreference !== undefined) return sessionPreference;
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    return saved !== 'false';
  } catch { /* Restricted storage still permits a session preference. */ }
  return true;
}
export function saveBoardSounds(enabled: boolean): boolean {
  sessionPreference = enabled;
  if (!enabled) {
    try { void context?.suspend().catch(() => undefined); } catch { /* Sound stays optional. */ }
  }
  try {
    localStorage.setItem(STORAGE_KEY, String(enabled));
    return true;
  } catch { return false; }
}

/** Browsers require a real gesture before sound; never create a context at startup. */
export function initializeBoardSounds(): void {
  if (initialized) return;
  initialized = true;
  const unlock = (event: Event) => {
    if (!event.isTrusted || !readBoardSounds() || !window.AudioContext) return;
    try {
      context ??= new AudioContext();
      if (context.state === 'suspended') void context.resume().catch(() => undefined);
    } catch { /* Sound is optional when Web Audio is unavailable. */ }
  };
  document.addEventListener('pointerdown', unlock, { capture: true, passive: true });
  document.addEventListener('keydown', unlock, { capture: true });
}

/** Low, short notes: a felted piece set down on wood. */
const tones: Record<BoardSound, readonly number[]> = {
  move: [196], capture: [165, 131], check: [294, 392], end: [262, 330, 392],
};

export function playBoardSound(sound: BoardSound, delay = 0): void {
  if (!readBoardSounds() || !context || context.state !== 'running') return;
  const audio = context;
  try {
    tones[sound].forEach((frequency, index) => {
      const oscillator = audio.createOscillator();
      const gain = audio.createGain();
      const start = audio.currentTime + delay + index * 0.075;
      oscillator.type = sound === 'capture' ? 'triangle' : 'sine';
      oscillator.frequency.setValueAtTime(frequency, start);
      gain.gain.setValueAtTime(0, start);
      gain.gain.linearRampToValueAtTime(0.06, start + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.001, start + 0.09);
      oscillator.connect(gain);
      gain.connect(audio.destination);
      oscillator.onended = () => { oscillator.disconnect(); gain.disconnect(); };
      oscillator.start(start);
      oscillator.stop(start + 0.1);
    });
  } catch { /* Audio must never be able to interrupt a move. */ }
}

export function playMoveSound(san: string, delay = 0): void {
  playBoardSound(/[+#]$/.test(san) ? 'check' : san.includes('x') ? 'capture' : 'move', delay);
}
