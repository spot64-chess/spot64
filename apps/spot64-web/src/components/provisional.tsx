/** A mistake's name, marked when the engine that found it has no passing accuracy check for that type. */
export function mistakeName(name: string, provisional: boolean): string {
  return provisional ? `${name} (provisional)` : name;
}

/** What the mark means, once per place that shows it. */
export function ProvisionalNote() {
  return <p className="meta">Provisional: this kind of mistake hasn’t passed Spot64’s accuracy check on the engine that found it, so it may be wrong more often.</p>;
}
