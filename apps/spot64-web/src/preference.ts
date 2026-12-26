/** One of a few options kept in localStorage, with a session value when storage is refused. */
export function choice<T extends string>(key: string, options: readonly T[], fallback: T): { read: () => T; save: (value: T) => boolean } {
  let session: T | undefined;
  return {
    read: () => {
      if (session !== undefined) return session;
      try {
        const stored = localStorage.getItem(key);
        return options.find(option => option === stored) ?? fallback;
      } catch { return fallback; } // Restricted storage still permits a session choice.
    },
    save: (value: T) => {
      session = value;
      try {
        localStorage.setItem(key, value);
        return true;
      } catch { return false; }
    },
  };
}

/** A switch, kept the same way. */
export function preference(key: string, fallback: boolean): { read: () => boolean; save: (enabled: boolean) => boolean } {
  const kept = choice(key, ['true', 'false'], fallback ? 'true' : 'false');
  return { read: () => kept.read() === 'true', save: enabled => kept.save(enabled ? 'true' : 'false') };
}
