import { Rules } from './Study';

/** A mistake's name, marked when the engine that found it has no passing accuracy check for that type. */
export function mistakeName(name: string, provisional: boolean): string {
  return provisional ? `${name} (provisional)` : name;
}

/** What the mark means, once per place that shows it. */
export function ProvisionalNote() {
  return <Rules title="What provisional means">
    <p>The engine that found this kind of mistake hasn’t passed Spot64’s accuracy check for it, so Spot64 may be wrong more often.</p>
  </Rules>;
}
