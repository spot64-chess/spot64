import type { CoachTone } from './api/types';
import { choice, preference } from './preference';

// The coach that names the reason for a mistake: off until the player turns it on in Settings.
const coach = preference('spot64-experimental-coach', false);
export const readExperimentalCoach = coach.read;
export const saveExperimentalCoach = coach.save;

/** How that coach speaks. It changes the words of a lesson and never a chess fact. */
export const COACH_TONES: readonly { value: CoachTone; label: string }[] = [
  { value: 'serious', label: 'Serious' },
  { value: 'cheerful', label: 'Cheerful' },
  { value: 'child', label: 'For a child' },
  { value: 'drama', label: 'Dramatic' },
];
const tone = choice<CoachTone>('spot64-coach-tone', COACH_TONES.map(option => option.value), 'serious');
export const readCoachTone = tone.read;
export const saveCoachTone = tone.save;
