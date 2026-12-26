// A switch kept in localStorage, with a session value when storage is refused.
export function preference(key: string, fallback: boolean): { read: () => boolean; save: (enabled: boolean) => boolean } {
  let session: boolean | undefined;
  return {
    read: () => {
      if (session !== undefined) return session;
      try {
        const stored = localStorage.getItem(key);
        if (stored === 'true' || stored === 'false') return stored === 'true';
      } catch { /* Restricted storage still permits a session preference. */ }
      return fallback;
    },
    save: (enabled: boolean) => {
      session = enabled;
      try {
        localStorage.setItem(key, String(enabled));
        return true;
      } catch { return false; }
    },
  };
}
