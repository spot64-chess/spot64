import { useEffect, useRef, useState } from 'react';
import { ApiClient, getStoredPlayerId } from '../api/client';
import { Button, Field, Panel, StatusLine } from './Primitives';

function readOwner(): string | null {
  try { return getStoredPlayerId(); } catch { return null; }
}

export function PlayerNameSettings() {
  const [playerId, setPlayerId] = useState(readOwner);
  useEffect(() => {
    const refresh = () => setPlayerId(readOwner());
    window.addEventListener('storage', refresh);
    window.addEventListener('focus', refresh);
    return () => {
      window.removeEventListener('storage', refresh);
      window.removeEventListener('focus', refresh);
    };
  }, []);
  return <Panel id="settings-name" tabIndex={-1} title="Display name">
    {playerId ? <OwnerNameSettings key={playerId} playerId={playerId} />
      : <StatusLine>Create your player from Today to set your display name.</StatusLine>}
  </Panel>;
}

function OwnerNameSettings({ playerId }: { playerId: string }) {
  const [name, setName] = useState('');
  const [savedName, setSavedName] = useState<string | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [loadRequest, setLoadRequest] = useState(0);
  const [saving, setSaving] = useState(false);
  const [saveStatus, setSaveStatus] = useState<'saved' | 'error' | null>(null);
  const savePending = useRef(false);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const profile = await ApiClient.getPlayerProfile(playerId);
        if (!cancelled) {
          const current = profile.display_name ?? '';
          setName(current);
          setSavedName(current);
        }
      } catch {
        if (!cancelled) setLoadError(true);
      }
    };
    void load();
    return () => { cancelled = true; };
  }, [playerId, loadRequest]);

  const trimmed = name.trim();
  const tooLong = Array.from(trimmed).length > 128;
  const canSave = trimmed !== '' && !tooLong && trimmed !== savedName && !saving;
  async function save() {
    if (!canSave || savePending.current || readOwner() !== playerId) return;
    savePending.current = true;
    setSaving(true);
    setSaveStatus(null);
    try {
      const profile = await ApiClient.updatePlayerDisplayName(playerId, trimmed);
      const current = profile.display_name ?? '';
      setName(current);
      setSavedName(current);
      setSaveStatus('saved');
    } catch {
      setSaveStatus('error');
    } finally {
      setSaving(false);
      savePending.current = false;
    }
  }

  if (loadError) return <>
    <StatusLine kind="error">Could not load your display name. Check your connection and try again.</StatusLine>
    <Button onClick={() => { setLoadError(false); setLoadRequest(value => value + 1); }}>Retry</Button>
  </>;
  if (savedName === null) return <StatusLine>Loading display name…</StatusLine>;

  return <form className="settings-stack" onSubmit={event => { event.preventDefault(); void save(); }}>
    <Field label="Display name" type="text" autoComplete="nickname" required maxLength={128} value={name} disabled={saving}
      hint="Choose a name of 1–128 characters. Your games and learning progress stay with your player."
      error={tooLong ? 'Enter at most 128 characters.' : name !== '' && trimmed === '' ? 'Enter a name.' : undefined}
      onChange={event => { setName(event.target.value); setSaveStatus(null); }} />
    <Button type="submit" variant="primary" disabled={!canSave}>{saving ? 'Saving…' : 'Save'}</Button>
    {saveStatus === 'saved' ? <StatusLine>Display name saved.</StatusLine> : null}
    {saveStatus === 'error' ? <StatusLine kind="error">Could not confirm your display name was saved. Try again.</StatusLine> : null}
  </form>;
}
