import { Rules } from './Study';

/** A mistake's name, marked when the engine that found it has no passing accuracy check for that type. */
export function mistakeName(name: string, provisional: boolean): string {
  return provisional ? `${name} (provisional)` : name;
}

/** What the mark means, for the rules a screen already has. */
export function ProvisionalRule() {
  return <p>A mistake marked (provisional) may be wrong more often: the engine that found it hasn’t passed Spot64’s accuracy check for it.</p>;
}

/** The same for a screen without rules of its own. */
export function ProvisionalNote() {
  return <Rules title="What provisional means"><ProvisionalRule /></Rules>;
}
