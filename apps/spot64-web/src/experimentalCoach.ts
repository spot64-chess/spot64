import { preference } from './preference';

// The coach that names the reason for a mistake: off until the player turns it on in Settings.
const coach = preference('spot64-experimental-coach', false);
export const readExperimentalCoach = coach.read;
export const saveExperimentalCoach = coach.save;
