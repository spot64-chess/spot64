import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { Button, LoadingLine, Panel, StatusLine } from './Primitives';
import { Rules } from './Study';
import { DEFAULT_NARRATOR_VOICE, NARRATOR_VOICES, initialModel, probeLocalExplanations, readExplanationAcceptance, readExplanationSettings, saveExplanationSettings, storedExplanationOwner } from '../api/explanationSettings';
import type { ExplanationAcceptance, ExplanationSettings, LocalExplanationProbe, NarratorVoice } from '../api/types';
import { acceptanceText, fallbackText, tooLargeText } from './explanationAcceptanceText';

const VOICE_LABELS: Record<NarratorVoice, string> = {
  coach: 'Coach: calm and encouraging (default)',
  terse: 'Terse: few words, no filler',
  playful: 'Playful: light and cheerful',
};
const VOICE_NAMES: Record<NarratorVoice, string> = { coach: 'Coach', terse: 'Terse', playful: 'Playful' };

/** Which wording new explanations get, in one sentence. A grant saved without a voice uses the default voice. */
function wordingInUse(settings: ExplanationSettings): string {
  if (settings.mode === 'operator') return 'The person who runs your Spot64 server chooses how explanations are worded.';
  if (settings.mode === 'local') return `Explanations are worded by ${settings.model} on this computer, in the ${VOICE_NAMES[settings.voice ?? DEFAULT_NARRATOR_VOICE]} voice.`;
  return 'Explanations use the built-in wording.';
}

export function LocalExplanationSettings() {
  const [refreshGeneration, refresh] = useState(0);
  useEffect(() => {
    const changed = () => refresh(value => value + 1);
    window.addEventListener('storage', changed);
    window.addEventListener('focus', changed);
    return () => {
      window.removeEventListener('storage', changed);
      window.removeEventListener('focus', changed);
    };
  }, []);
  const playerId = storedExplanationOwner();
  return <Panel id="settings-explanations" tabIndex={-1} className="settings-stack" title="Explanations">
    {playerId ? <OwnerSettings key={playerId} playerId={playerId} refreshGeneration={refreshGeneration} /> : <>
      <Intro />
      <StatusLine>Sign in to change how Spot64 words its explanations.</StatusLine>
      <ExplanationDetails />
    </>}
  </Panel>;
}

function AcceptanceSummary({ acceptance }: { acceptance: ExplanationAcceptance }) {
  // Players who never tried a model see no rate at all.
  if (acceptance.models.length === 0) return null;
  return <>
    <p>How often each language model's wording of your saved lessons passed Spot64's checks. Each model is counted on its own.</p>
    <ul>
      {acceptance.models.map(entry => {
        const notes = [fallbackText(entry), tooLargeText(entry)].filter(Boolean);
        return <li key={entry.model}>{[acceptanceText(entry), ...notes].join(' ')}</li>;
      })}
    </ul>
  </>;
}

function Intro() {
  return <p>Spot64 words its explanations from built-in templates. You can let a language model running on this computer word them instead.</p>;
}

function ExplanationDetails({ settings, probe }: { settings?: ExplanationSettings | null; probe?: LocalExplanationProbe | null }) {
  // On a server whose operator chose the wording, the player's own options do not apply.
  if (settings?.mode === 'operator') return null;
  return <Rules>
    <p>This is off by default. Spot64 looks for Ollama on this computer without sending any chess data or downloading models. If Ollama is not running, start it and look again. If no compatible models are installed, install one in Ollama first.</p>
    {probe?.available && probe.recommended_model && !probe.models.includes(probe.recommended_model) ? <p>The recommended model is {probe.recommended_model}. It needs a GPU with 4 GiB free. To install it, run <code>spot64-cli narrator install</code> (see the user guide), then look again. Without a language model, explanations use the built-in templates.</p> : null}
  </Rules>;
}

function OwnerSettings({ playerId, refreshGeneration }: { playerId: string; refreshGeneration: number }) {
  const [settings, setSettings] = useState<ExplanationSettings | null>(null);
  const [acceptance, setAcceptance] = useState<ExplanationAcceptance | null>(null);
  const [acceptanceError, setAcceptanceError] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [probe, setProbe] = useState<LocalExplanationProbe | null>(null);
  const [model, setModel] = useState('');
  const [voice, setVoice] = useState<NarratorVoice>(DEFAULT_NARRATOR_VOICE);
  const [consent, setConsent] = useState(false);
  // The last save that succeeded, confirmed beside the button that made it until the next change.
  const [saved, setSaved] = useState<'enable' | 'disable' | null>(null);
  const [activity, setActivity] = useState<'read' | 'action' | null>(null);
  const [error, setError] = useState('');
  const controller = useRef<{ abort: AbortController; kind: 'read' | 'action' } | null>(null);
  const refreshed = useRef<number | null>(null);
  const busy = activity !== null;
  const selectId = useId();
  const voiceId = useId();

  const beginRequest = useCallback((kind: 'read' | 'action', preemptRead = false) => {
    if (storedExplanationOwner() !== playerId) return null;
    const pending = controller.current;
    if (pending) {
      if (!preemptRead || pending.kind !== 'read') return null;
      pending.abort.abort();
    }
    const request = { abort: new AbortController(), kind };
    controller.current = request;
    const current = () => controller.current === request && !request.abort.signal.aborted && storedExplanationOwner() === playerId;
    setActivity(kind);
    setError('');
    setConsent(false);
    return {
      signal: request.abort.signal,
      current,
      finish: () => {
        if (controller.current !== request) return;
        controller.current = null;
        setActivity(null);
      },
    };
  }, [playerId]);

  const readAcceptance = useCallback((request: { signal: AbortSignal; current: () => boolean }) => readExplanationAcceptance(playerId, request.signal).then(value => {
    if (request.current()) { setAcceptance(value); setAcceptanceError(false); }
  }, () => {
    if (request.current()) { setAcceptance(null); setAcceptanceError(true); }
  }), [playerId]);

  useEffect(() => () => {
    controller.current?.abort.abort();
    controller.current = null;
    refreshed.current = null;
  }, [playerId]);

  useEffect(() => {
    // Coalesce focus changes during a request and read only after it finishes.
    if (activity !== null || refreshed.current === refreshGeneration) return;
    const request = beginRequest('read');
    if (!request) return;
    refreshed.current = refreshGeneration;
    // A refresh can show a change made elsewhere, so this window's confirmation no longer applies.
    void Promise.all([
      readExplanationSettings(playerId, request.signal).then(value => {
        if (request.current()) { setSettings(value); setUncertain(false); setSaved(null); if (value.voice) setVoice(value.voice); }
      }).catch(() => {
        if (request.current()) { setSaved(null); setError('Could not read explanation settings. Check that you are signed in and connected to Spot64, then return to Settings.'); }
      }),
      readAcceptance(request),
    ]).finally(request.finish);
  }, [activity, beginRequest, playerId, readAcceptance, refreshGeneration]);

  async function act(action: 'probe' | 'enable' | 'disable') {
    if (settings?.mode === 'operator' || storedExplanationOwner() !== playerId) return;
    if (action === 'enable' && (!consent || !model || !probe?.models.includes(model))) return;
    const request = beginRequest('action', action === 'disable' && uncertain);
    if (!request) return;
    setSaved(null);
    try {
      if (action === 'probe') {
        setProbe(null);
        setModel('');
        const detected = await probeLocalExplanations(playerId, request.signal);
        if (request.current()) { setProbe(detected); setModel(initialModel(detected, settings?.mode === 'local' ? settings.model : null)); }
      } else {
        const result = await saveExplanationSettings(playerId, action === 'disable' ? null : model, request.signal, voice);
        if (request.current()) { setSettings(result); setUncertain(false); setSaved(action); }
        // The model in use is listed first, so a change reorders the counts.
        await readAcceptance(request);
      }
    } catch {
      if (request.current()) {
        if (action !== 'probe') { setSettings(null); setUncertain(true); }
        setError(action === 'probe'
          ? 'Could not look for a language model. Check that it is running and that Spot64 is connected, then look again.'
          : 'Could not confirm saved settings. Choose Use built-in wording to turn off the language model, or return to Settings to check what was saved before generating explanations.');
      }
    } finally {
      request.finish();
    }
  }

  if (storedExplanationOwner() !== playerId) return <StatusLine>Reopen Settings with your current player.</StatusLine>;
  const inUse = settings?.mode === 'local' ? { model: settings.model, voice: settings.voice ?? DEFAULT_NARRATOR_VOICE } : null;
  // With a model in use, the agreement and the button only switch to another model or voice.
  const unchanged = inUse !== null && model === inUse.model && voice === inUse.voice;
  return <>
    {settings?.mode !== 'operator' ? <Intro /> : null}
    {uncertain ? <StatusLine>Spot64 could not confirm which wording is in use. Choose Use built-in wording to turn off the language model.</StatusLine> : settings ? <StatusLine>{wordingInUse(settings)}</StatusLine> : null}
    {acceptance ? <AcceptanceSummary acceptance={acceptance} /> : null}
    {acceptanceError ? <StatusLine kind="error">Could not read how often language model wording passed the checks. Return to Settings to try again.</StatusLine> : null}
    {busy ? <LoadingLine>Loading explanation settings…</LoadingLine> : null}
    {error ? <StatusLine kind="error">{error}</StatusLine> : null}
    {(settings || uncertain) && settings?.mode !== 'operator' ? <>
      <Button disabled={busy} onClick={() => { void act('probe'); }}>Look for a language model on this computer</Button>
      {probe && !probe.available ? <StatusLine>No language model is running. Start it, then look again.</StatusLine> : null}
      {probe?.available && probe.models.length === 0 ? <StatusLine>No compatible language models found. Install one, then look again.</StatusLine> : null}
      {probe?.available && probe.recommended_model && !probe.models.includes(probe.recommended_model) ? <p>The recommended language model is not installed. See How this works.</p> : null}
      {probe?.available && probe.models.length > 0 ? <>
        <label htmlFor={selectId}>Language model</label>
        <select id={selectId} value={model} disabled={busy} onChange={event => { setModel(event.target.value); setConsent(false); setSaved(null); }}>
          {probe.models.map(name => <option key={name} value={name}>{name === probe.recommended_model ? `${name} (recommended)` : name}</option>)}
        </select>
        <label htmlFor={voiceId}>Explanation voice</label>
        <select id={voiceId} value={voice} disabled={busy} onChange={event => { setVoice(event.target.value as NarratorVoice); setSaved(null); }}>
          {NARRATOR_VOICES.map(name => <option key={name} value={name}>{VOICE_LABELS[name]}</option>)}
        </select>
        <p>The voice changes the tone, not the chess facts. All facts come from the chess engine and are checked whatever voice you choose.</p>
        <p>The chosen language model ({model}) receives checked chess facts for new explanations. It can store or forward these facts. Only use a model you trust. Existing lessons are not rewritten. If the model takes too long or gives an invalid answer, Spot64 uses built-in wording.</p>
        {inUse ? <p>{inUse.model} is in use with the {VOICE_NAMES[inUse.voice]} voice. To switch, choose another model or voice, tick the box and choose Use this language model.</p> : null}
        <label><input type="checkbox" checked={consent} disabled={busy || unchanged} onChange={event => setConsent(event.target.checked)} /> I agree to send checked chess facts to this language model.</label>
        <Button disabled={busy || !consent || !model || unchanged} onClick={() => { void act('enable'); }}>Use this language model</Button>
        {saved === 'enable' && settings ? <StatusLine>Saved. {wordingInUse(settings)}</StatusLine> : null}
      </> : null}
      {uncertain || settings?.mode === 'local' ? <Button disabled={uncertain ? activity === 'action' : busy} onClick={() => { void act('disable'); }}>Use built-in wording</Button> : null}
      {saved === 'disable' && settings ? <StatusLine>Saved. {wordingInUse(settings)}</StatusLine> : null}
    </> : null}
    <ExplanationDetails settings={settings} probe={probe} />
  </>;
}
