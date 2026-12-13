import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { LocalExplanationSettings } from './LocalExplanationSettings';
import { acceptanceText, fallbackText, tooLargeText } from './explanationAcceptanceText';
import type { ExplanationAcceptance, ModelAcceptance } from '../api/types';
import { apiFetch } from '../platform';

vi.mock('../platform', () => ({ apiBase: () => '/v1', apiFetch: vi.fn() }));
const platformFetch = vi.mocked(apiFetch);
// Settings reads and saves; the acceptance counts are read on their own route.
const fetchMock = vi.fn<typeof apiFetch>();
const acceptanceMock = vi.fn<typeof apiFetch>();
const NO_ACCEPTANCE: ExplanationAcceptance = { minimum_tried: 20, models: [] };

function owner(id = 'player/one') {
  localStorage.setItem('spot64_player_id', id);
  localStorage.setItem(`spot64_player_token:${id}`, `test-token-${id}`);
}

function response(body: unknown) {
  return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
}

function entry(fields: Partial<ModelAcceptance> & Pick<ModelAcceptance, 'model'>): ModelAcceptance {
  return { current: false, tried: 0, passed: 0, rate: null, low: null, high: null, fallbacks: {}, rejections: {}, too_large: 0, ...fields };
}

beforeEach(() => {
  localStorage.clear();
  fetchMock.mockReset();
  acceptanceMock.mockReset();
  acceptanceMock.mockImplementation(() => Promise.resolve(response(NO_ACCEPTANCE)));
  platformFetch.mockReset();
  platformFetch.mockImplementation((input, init) => (String(input).endsWith('/acceptance') ? acceptanceMock : fetchMock)(input, init));
});
afterEach(cleanup);

describe('Local explanation settings', () => {
  it('does not create an identity or request anything without an existing bearer', () => {
    const view = render(<LocalExplanationSettings />);
    expect(screen.getByText('Sign in to change how Spot64 words its explanations.')).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
    localStorage.setItem('spot64_player_id', 'no-token');
    view.rerender(<LocalExplanationSettings />);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(localStorage.getItem('spot64_player_token:no-token')).toBeNull();
  });

  it('probes only explicitly and requires fresh consent for each model change', async () => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'disabled', model: null }))
      .mockResolvedValueOnce(response({ available: true, models: ['local:a', 'local:b'] }))
      .mockResolvedValueOnce(response({ mode: 'local', model: 'local:b' }));
    render(<LocalExplanationSettings />);
    const detect = await screen.findByRole('button', { name: 'Look for a language model on this computer' });
    expect(screen.getByRole('region', { name: 'Explanations' })).toBeInTheDocument();
    expect(screen.getByText('Spot64 words its explanations from built-in templates. You can let a language model running on this computer word them instead.')).toBeVisible();
    expect(screen.getByText('Explanations use the built-in wording.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Use built-in wording' })).not.toBeInTheDocument();
    const details = screen.getByText('How this works').closest('details');
    expect(details).not.toHaveAttribute('open');
    expect(details).toHaveTextContent('This is off by default.');
    expect(details).toHaveTextContent('Ollama on this computer without sending any chess data or downloading models.');
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe('/v1/players/player%2Fone/explanation-settings');
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: 'GET', headers: { Authorization: ['Bearer', 'test-token-player/one'].join(' ') } });
    fireEvent.click(detect);
    const consent = await screen.findByRole('checkbox');
    expect(consent).not.toBeChecked();
    expect(screen.getByRole('button', { name: 'Use this language model' })).toBeDisabled();
    expect(fetchMock.mock.calls[1][1]).toMatchObject({ method: 'POST' });
    expect(fetchMock.mock.calls[1][0]).toBe('/v1/players/player%2Fone/explanation-settings/probe');
    expect(fetchMock.mock.calls[1][1]).not.toHaveProperty('body');
    fireEvent.click(consent);
    fireEvent.change(screen.getByRole('combobox', { name: 'Language model' }), { target: { value: 'local:b' } });
    expect(consent).not.toBeChecked();
    expect(screen.getByRole('button', { name: 'Use this language model' })).toBeDisabled();
    const disclosure = screen.getByText(/can store or forward these facts/);
    expect(disclosure).toBeVisible();
    expect(disclosure).toHaveTextContent('Existing lessons are not rewritten');
    fireEvent.click(consent);
    fireEvent.click(screen.getByRole('button', { name: 'Use this language model' }));
    expect(await screen.findByText('Explanations are worded by local:b on this computer, in the Coach voice.')).toBeVisible();
    // The result is confirmed beside the button, and the same choice can't be made again.
    const button = screen.getByRole('button', { name: 'Use this language model' });
    expect(button.nextElementSibling).toHaveTextContent('Saved. Explanations are worded by local:b on this computer, in the Coach voice.');
    expect(screen.getByText('local:b is in use with the Coach voice. To switch, choose another model or voice, tick the box and choose Use this language model.')).toBeVisible();
    expect(button).toBeDisabled();
    expect(consent).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Use built-in wording' })).toBeEnabled();
    expect(fetchMock.mock.calls[2][1]).toMatchObject({ method: 'PUT', body: JSON.stringify({ model: 'local:b', consent: true, voice: 'coach' }) });
    expect(consent).not.toBeChecked();
  });

  it('switches the voice of the model in use and says which model and voice now word explanations', async () => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'local', model: 'local:a', voice: null }))
      .mockResolvedValueOnce(response({ available: true, models: ['local:a', 'local:b'] }))
      .mockResolvedValueOnce(response({ mode: 'local', model: 'local:a', voice: 'playful' }));
    render(<LocalExplanationSettings />);
    expect(await screen.findByText('Explanations are worded by local:a on this computer, in the Coach voice.')).toBeVisible();
    fireEvent.click(await screen.findByRole('button', { name: 'Look for a language model on this computer' }));
    const consent = await screen.findByRole('checkbox');
    expect(screen.getByRole('combobox', { name: 'Language model' })).toHaveValue('local:a');
    expect(consent).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Use this language model' })).toBeDisabled();
    fireEvent.change(screen.getByRole('combobox', { name: 'Explanation voice' }), { target: { value: 'playful' } });
    expect(consent).toBeEnabled();
    fireEvent.click(consent);
    fireEvent.click(screen.getByRole('button', { name: 'Use this language model' }));
    expect(await screen.findByText('Explanations are worded by local:a on this computer, in the Playful voice.')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Use this language model' }).nextElementSibling)
      .toHaveTextContent('Saved. Explanations are worded by local:a on this computer, in the Playful voice.');
    expect(fetchMock.mock.calls[2][1]).toMatchObject({ method: 'PUT', body: JSON.stringify({ model: 'local:a', consent: true, voice: 'playful' }) });
    fireEvent.change(screen.getByRole('combobox', { name: 'Language model' }), { target: { value: 'local:b' } });
    expect(screen.queryByText(/^Saved\./)).not.toBeInTheDocument();
  });

  it('sends the chosen narrator voice with the grant and shows the saved voice', async () => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'disabled', model: null, voice: null }))
      .mockResolvedValueOnce(response({ available: true, models: ['local:a'] }))
      .mockResolvedValueOnce(response({ mode: 'local', model: 'local:a', voice: 'terse' }));
    render(<LocalExplanationSettings />);
    fireEvent.click(await screen.findByRole('button', { name: 'Look for a language model on this computer' }));
    const voice = await screen.findByRole('combobox', { name: 'Explanation voice' });
    expect(voice).toHaveValue('coach');
    expect(screen.getAllByRole('option').map(option => option.getAttribute('value'))).toEqual(['local:a', 'coach', 'terse', 'playful']);
    fireEvent.change(voice, { target: { value: 'terse' } });
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: 'Use this language model' }));
    expect(await screen.findByText('Explanations are worded by local:a on this computer, in the Terse voice.')).toBeInTheDocument();
    expect(fetchMock.mock.calls[2][1]).toMatchObject({ method: 'PUT', body: JSON.stringify({ model: 'local:a', consent: true, voice: 'terse' }) });
  });

  it('reads persisted enablement on remount and disables without probing', async () => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'local', model: 'local:a' }))
      .mockResolvedValueOnce(response({ mode: 'local', model: 'local:a' }))
      .mockResolvedValueOnce(response({ mode: 'disabled', model: null }));
    const first = render(<LocalExplanationSettings />);
    await screen.findByText('Explanations are worded by local:a on this computer, in the Coach voice.');
    first.unmount();
    render(<LocalExplanationSettings />);
    await screen.findByText('Explanations are worded by local:a on this computer, in the Coach voice.');
    await waitFor(() => expect(screen.getByRole('button', { name: 'Use built-in wording' })).toBeEnabled());
    fireEvent.click(screen.getByRole('button', { name: 'Use built-in wording' }));
    await screen.findByText('Explanations use the built-in wording.');
    expect(screen.getByText('Saved. Explanations use the built-in wording.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Use built-in wording' })).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.map(call => call[1]?.method)).toEqual(['GET', 'GET', 'PUT']);
    expect(fetchMock.mock.calls[2][1]?.body).toBe(JSON.stringify({ model: null, consent: false }));
  });

  it.each(['focus', 'storage'])('refreshes the same owner persisted status on %s without clearing the last confirmed status', async eventType => {
    owner();
    const { promise: pendingRefresh, resolve: finishRefresh } = Promise.withResolvers<Response>();
    fetchMock.mockResolvedValueOnce(response({ mode: 'disabled', model: null }))
      .mockReturnValueOnce(pendingRefresh);
    render(<LocalExplanationSettings />);
    await screen.findByText('Explanations use the built-in wording.');
    await waitFor(() => expect(screen.getByRole('button', { name: 'Look for a language model on this computer' })).toBeEnabled());

    fireEvent(window, new Event(eventType));
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(screen.getByText('Explanations use the built-in wording.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Look for a language model on this computer' })).toBeDisabled();
    expect(fetchMock.mock.calls[1][0]).toBe('/v1/players/player%2Fone/explanation-settings');
    expect(fetchMock.mock.calls[1][1]).toMatchObject({ method: 'GET' });

    await act(async () => { finishRefresh(response({ mode: 'local', model: 'local:external' })); });
    expect(await screen.findByText('Explanations are worded by local:external on this computer, in the Coach voice.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Use built-in wording' })).toBeEnabled();
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.map(call => call[1]?.method)).toEqual(['GET', 'GET']);
  });

  it('restores revocation after a refresh settles during a transient owner change', async () => {
    owner();
    const { promise, resolve } = Promise.withResolvers<Response>();
    fetchMock.mockResolvedValueOnce(response({ mode: 'local', model: 'local:initial' }))
      .mockReturnValueOnce(promise)
      .mockResolvedValueOnce(response({ mode: 'local', model: 'local:refreshed' }))
      .mockResolvedValueOnce(response({ mode: 'disabled', model: null }));
    render(<LocalExplanationSettings />);
    const revocation = await screen.findByRole('button', { name: 'Use built-in wording' });
    await waitFor(() => expect(revocation).toBeEnabled());

    fireEvent(window, new Event('focus'));
    expect(revocation).toBeDisabled();
    // The parent has not rendered the intermediate owner when the request settles.
    owner('other');
    await act(async () => { resolve(response({ mode: 'local', model: 'local:stale' })); });
    owner();
    fireEvent(window, new StorageEvent('storage', { key: 'spot64_player_id' }));

    expect(await screen.findByText('Explanations are worded by local:refreshed on this computer, in the Coach voice.')).toBeInTheDocument();
    expect(screen.queryByText(/local:stale/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Use built-in wording' }));
    expect(await screen.findByText('Explanations use the built-in wording.')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenLastCalledWith('/v1/players/player%2Fone/explanation-settings', expect.objectContaining({
      method: 'PUT', body: JSON.stringify({ model: null, consent: false }),
    }));
  });

  it('defers and coalesces same-owner refreshes until the pending save finishes', async () => {
    owner();
    const { promise: pendingSave, resolve: finishSave } = Promise.withResolvers<Response>();
    const { promise: pendingRefresh, resolve: finishRefresh } = Promise.withResolvers<Response>();
    fetchMock.mockResolvedValueOnce(response({ mode: 'disabled', model: null }))
      .mockResolvedValueOnce(response({ available: true, models: ['local:a'] }))
      .mockReturnValueOnce(pendingSave)
      .mockReturnValueOnce(pendingRefresh);
    render(<LocalExplanationSettings />);
    fireEvent.click(await screen.findByRole('button', { name: 'Look for a language model on this computer' }));
    const consent = await screen.findByRole('checkbox');
    fireEvent.click(consent);
    fireEvent.click(screen.getByRole('button', { name: 'Use this language model' }));
    const saveSignal = fetchMock.mock.calls[2][1]?.signal;

    fireEvent(window, new Event('focus'));
    fireEvent(window, new Event('storage'));
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(saveSignal?.aborted).toBe(false);
    expect(consent).not.toBeChecked();
    expect(screen.getByRole('button', { name: 'Use this language model' })).toBeDisabled();

    await act(async () => { finishSave(response({ mode: 'local', model: 'local:a' })); });
    expect(await screen.findByText('Explanations are worded by local:a on this computer, in the Coach voice.')).toBeInTheDocument();
    expect(screen.getByText('Saved. Explanations are worded by local:a on this computer, in the Coach voice.')).toBeInTheDocument();
    expect(screen.queryByText('Explanations use the built-in wording.')).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.map(call => call[1]?.method)).toEqual(['GET', 'POST', 'PUT', 'GET']);
    await act(async () => { finishRefresh(response({ mode: 'local', model: 'local:other' })); });
    expect(await screen.findByText('Explanations are worded by local:other on this computer, in the Coach voice.')).toBeInTheDocument();
    expect(screen.queryByText(/^Saved\./)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Use built-in wording' })).toBeEnabled();
    expect(saveSignal?.aborted).toBe(false);
  });

  it('shows unknown persisted status after failed enablement and allows immediate revocation without new consent', async () => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'disabled', model: null }))
      .mockResolvedValueOnce(response({ available: true, models: ['local:a'] }))
      .mockRejectedValueOnce(new Error('save response lost'))
      .mockResolvedValueOnce(response({ mode: 'disabled', model: null }));
    render(<LocalExplanationSettings />);
    fireEvent.click(await screen.findByRole('button', { name: 'Look for a language model on this computer' }));
    const consent = await screen.findByRole('checkbox');
    fireEvent.click(consent);
    fireEvent.click(screen.getByRole('button', { name: 'Use this language model' }));

    expect(await screen.findByText(/Spot64 could not confirm which wording is in use/)).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Could not confirm saved settings');
    expect(screen.queryByText('Explanations use the built-in wording.')).not.toBeInTheDocument();
    expect(screen.queryByText(/Explanations are worded by/)).not.toBeInTheDocument();
    expect(screen.queryByText(/^Saved\./)).not.toBeInTheDocument();
    expect(consent).not.toBeChecked();
    expect(screen.getByRole('button', { name: 'Use this language model' })).toBeDisabled();
    const disable = screen.getByRole('button', { name: 'Use built-in wording' });
    expect(disable).toBeEnabled();
    fireEvent.click(disable);

    expect(await screen.findByText('Explanations use the built-in wording.')).toBeInTheDocument();
    expect(screen.queryByText(/Spot64 could not confirm which wording is in use/)).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(disable).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.map(call => call[1]?.method)).toEqual(['GET', 'POST', 'PUT', 'PUT']);
    expect(fetchMock.mock.calls[3][1]?.body).toBe(JSON.stringify({ model: null, consent: false }));
  });

  it('shows unknown persisted status after failed revocation and permits retry without detection', async () => {
    owner();
    const { promise: pendingSave, reject: failSave } = Promise.withResolvers<Response>();
    const { promise: pendingRefresh, resolve: finishRefresh } = Promise.withResolvers<Response>();
    fetchMock.mockResolvedValueOnce(response({ mode: 'local', model: 'local:a' }))
      .mockReturnValueOnce(pendingSave)
      .mockReturnValueOnce(pendingRefresh)
      .mockResolvedValueOnce(response({ mode: 'disabled', model: null }));
    render(<LocalExplanationSettings />);
    await screen.findByText('Explanations are worded by local:a on this computer, in the Coach voice.');
    const disable = screen.getByRole('button', { name: 'Use built-in wording' });
    await waitFor(() => expect(disable).toBeEnabled());
    fireEvent.click(disable);
    const saveSignal = fetchMock.mock.calls[1][1]?.signal;
    fireEvent(window, new Event('focus'));
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(saveSignal?.aborted).toBe(false);
    await act(async () => { failSave(new Error('revoke response lost')); });

    expect(await screen.findByText(/Spot64 could not confirm which wording is in use/)).toBeInTheDocument();
    expect(screen.queryByText(/Explanations are worded by/)).not.toBeInTheDocument();
    expect(screen.queryByText('Explanations use the built-in wording.')).not.toBeInTheDocument();
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    expect(disable).toBeEnabled();
    fireEvent.click(disable);
    const refreshSignal = fetchMock.mock.calls[2][1]?.signal;
    await act(async () => { finishRefresh(response({ mode: 'local', model: 'local:a' })); });
    expect(refreshSignal?.aborted).toBe(true);

    expect(await screen.findByText('Explanations use the built-in wording.')).toBeInTheDocument();
    expect(screen.queryByText(/Spot64 could not confirm which wording is in use/)).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(fetchMock.mock.calls.map(call => call[1]?.method)).toEqual(['GET', 'PUT', 'GET', 'PUT']);
    expect(fetchMock.mock.calls[3][1]?.body).toBe(JSON.stringify({ model: null, consent: false }));
  });

  it.each([
    [{ available: false, models: [] }, 'No language model is running.'],
    [{ available: true, models: [] }, 'No compatible language models found.'],
  ])('explains detection state without offering consent: %j', async (probe, message) => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'disabled', model: null })).mockResolvedValueOnce(response(probe));
    render(<LocalExplanationSettings />);
    fireEvent.click(await screen.findByRole('button', { name: 'Look for a language model on this computer' }));
    await screen.findByText(new RegExp(message));
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('preselects the recommended narrator model but keeps a saved model', async () => {
    const recommended = 'spot64-narrator-gemma4-e4b-q3km:latest';
    const probe = { available: true, models: ['local:a', recommended, 'local:b'], recommended_model: recommended };
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'disabled', model: null })).mockResolvedValueOnce(response(probe));
    const view = render(<LocalExplanationSettings />);
    fireEvent.click(await screen.findByRole('button', { name: 'Look for a language model on this computer' }));
    expect(await screen.findByRole('combobox', { name: 'Language model' })).toHaveValue(recommended);
    expect(screen.getByRole('option', { name: `${recommended} (recommended)` })).toBeInTheDocument();
    expect(screen.queryByText(/is not installed/)).not.toBeInTheDocument();
    view.unmount();

    fetchMock.mockReset();
    fetchMock.mockResolvedValueOnce(response({ mode: 'local', model: 'local:b', voice: 'coach' })).mockResolvedValueOnce(response(probe));
    render(<LocalExplanationSettings />);
    fireEvent.click(await screen.findByRole('button', { name: 'Look for a language model on this computer' }));
    expect(await screen.findByRole('combobox', { name: 'Language model' })).toHaveValue('local:b');
  });

  it('names the install step when the recommended model is missing', async () => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'disabled', model: null }))
      .mockResolvedValueOnce(response({ available: true, models: ['local:a'], recommended_model: 'spot64-narrator-gemma4-e4b-q3km:latest' }));
    render(<LocalExplanationSettings />);
    fireEvent.click(await screen.findByRole('button', { name: 'Look for a language model on this computer' }));
    expect(await screen.findByRole('combobox', { name: 'Language model' })).toHaveValue('local:a');
    expect(screen.getByText('The recommended language model is not installed. See How this works.')).toBeVisible();
    const details = screen.getByText('How this works').closest('details');
    expect(details).not.toHaveAttribute('open');
    expect(details).toHaveTextContent('spot64-cli narrator install');
    expect(details).toHaveTextContent('built-in templates');
  });

  it('keeps operator configuration read-only', async () => {
    owner();
    fetchMock.mockResolvedValue(response({ mode: 'operator', model: 'managed' }));
    render(<LocalExplanationSettings />);
    await screen.findByText('The person who runs your Spot64 server chooses how explanations are worded.');
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
    // The player's own options do not apply, so neither their offer nor the Ollama details show.
    expect(screen.queryByText(/You can let a language model/)).not.toBeInTheDocument();
    expect(screen.queryByText('How this works')).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('abandons an old owner probe and an unmounted load', async () => {
    owner('one');
    const { promise: pendingProbe, resolve: finishProbe } = Promise.withResolvers<Response>();
    fetchMock.mockResolvedValueOnce(response({ mode: 'disabled', model: null }))
      .mockReturnValueOnce(pendingProbe)
      .mockResolvedValueOnce(response({ mode: 'disabled', model: null }));
    const view = render(<LocalExplanationSettings />);
    fireEvent.click(await screen.findByRole('button', { name: 'Look for a language model on this computer' }));
    const oldSignal = fetchMock.mock.calls[1][1]?.signal;
    owner('two');
    fireEvent(window, new Event('storage'));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));
    await act(async () => { finishProbe(response({ available: true, models: ['old-owner-model'] })); });
    expect(oldSignal?.aborted).toBe(true);
    expect(screen.queryByText('old-owner-model')).not.toBeInTheDocument();
    view.unmount();
    const { promise: pendingLoad, resolve: finishLoad } = Promise.withResolvers<Response>();
    fetchMock.mockReturnValueOnce(pendingLoad);
    const next = render(<LocalExplanationSettings />);
    const loadSignal = fetchMock.mock.calls[3][1]?.signal;
    next.unmount();
    await act(async () => { finishLoad(response({ mode: 'local', model: 'late-model' })); });
    expect(loadSignal?.aborted).toBe(true);
    expect(screen.queryByText(/late-model/)).not.toBeInTheDocument();
  });

  it('shows actionable failures without automatic retries', async () => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'disabled', model: null })).mockRejectedValueOnce(new Error('offline'));
    render(<LocalExplanationSettings />);
    fireEvent.click(await screen.findByRole('button', { name: 'Look for a language model on this computer' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Check that it is running and that Spot64 is connected, then look again.');
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('lists the model in use first and each earlier model on its own line with why the rest used built-in wording', async () => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'local', model: 'local:b', voice: 'coach' }));
    acceptanceMock.mockImplementation(() => Promise.resolve(response({
      minimum_tried: 20,
      models: [
        entry({ model: 'ollama/local:b', current: true, tried: 25, passed: 18, rate: 0.72, low: 0.524, high: 0.857, fallbacks: { rejected: 4, timeout: 2, provider_error: 1 }, too_large: 2 }),
        entry({ model: 'ollama/local:a', tried: 3, passed: 3 }),
      ],
    })));
    render(<LocalExplanationSettings />);
    const items = await screen.findAllByRole('listitem');
    expect(items.map(item => item.textContent)).toEqual([
      'ollama/local:b worded 18 of the 25 lesson explanations it tried (72%, likely between 52% and 86%). The rest used the built-in wording: 4 failed a check, 2 took too long, 1 could not reach the model. 2 lessons were too long to send to it and used the built-in wording.',
      'ollama/local:a worded 3 of the 3 lesson explanations it tried. Not enough explanations yet to estimate a rate.',
    ]);
    expect(acceptanceMock.mock.calls[0][0]).toBe('/v1/players/player%2Fone/explanation-settings/acceptance');
    const id = 'player/one';
    expect(acceptanceMock.mock.calls[0][1]).toMatchObject({ method: 'GET', headers: { Authorization: `Bearer ${localStorage.getItem(`spot64_player_token:${id}`)}` } });
  });

  it('shows no rate for a player who never tried a model', async () => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'disabled', model: null }));
    render(<LocalExplanationSettings />);
    expect(await screen.findByText('Explanations use the built-in wording.')).toBeVisible();
    await waitFor(() => expect(acceptanceMock).toHaveBeenCalledTimes(1));
    expect(screen.queryByText(/passed Spot64's checks/)).not.toBeInTheDocument();
    expect(screen.queryByRole('list')).not.toBeInTheDocument();
  });

  it('shows the counts for lessons worded by the operator\'s model', async () => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'operator', model: null }));
    acceptanceMock.mockImplementation(() => Promise.resolve(response({ minimum_tried: 20, models: [entry({ model: 'openai/managed', tried: 2, passed: 1, fallbacks: { invalid_evidence: 1 } })] })));
    render(<LocalExplanationSettings />);
    expect(await screen.findByRole('listitem')).toHaveTextContent('openai/managed worded 1 of the 2 lesson explanations it tried. Not enough explanations yet to estimate a rate. The rest used the built-in wording: 1 had engine evidence Spot64 could not use.');
  });

  it('keeps the wording settings usable when the counts cannot be read', async () => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'disabled', model: null }));
    acceptanceMock.mockImplementation(() => Promise.reject(new Error('offline')));
    render(<LocalExplanationSettings />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not read how often language model wording passed the checks.');
    expect(screen.getByText('Explanations use the built-in wording.')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Look for a language model on this computer' })).toBeEnabled();
  });

  it('rereads the counts after the model in use changes', async () => {
    owner();
    fetchMock.mockResolvedValueOnce(response({ mode: 'local', model: 'local:a', voice: 'coach' }))
      .mockResolvedValueOnce(response({ mode: 'disabled', model: null }));
    acceptanceMock.mockImplementationOnce(() => Promise.resolve(response({ minimum_tried: 20, models: [entry({ model: 'ollama/local:a', current: true })] })));
    render(<LocalExplanationSettings />);
    expect(await screen.findByRole('listitem')).toHaveTextContent('ollama/local:a has no recorded lesson explanations yet.');
    fireEvent.click(screen.getByRole('button', { name: 'Use built-in wording' }));
    expect(await screen.findByText('Saved. Explanations use the built-in wording.')).toBeVisible();
    expect(acceptanceMock).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole('listitem')).not.toBeInTheDocument();
  });

  it('words counts and fallbacks for one model', () => {
    expect(acceptanceText(entry({ model: 'm', tried: 1, passed: 0, fallbacks: { timeout: 1 } }))).toBe('m worded 0 of the 1 lesson explanation it tried. Not enough explanations yet to estimate a rate.');
    expect(fallbackText(entry({ model: 'm', tried: 1, passed: 1 }))).toBe('');
    expect(acceptanceText(entry({ model: 'm', tried: 20, passed: 20, rate: 1, low: 0.839, high: 1 }))).toBe('m worded 20 of the 20 lesson explanations it tried (100%, likely between 84% and 100%).');
  });

  it('words lessons too long to send apart from the ones a model tried', () => {
    expect(tooLargeText(entry({ model: 'm' }))).toBe('');
    expect(tooLargeText(entry({ model: 'm', too_large: 1 }))).toBe('1 lesson was too long to send to it and used the built-in wording.');
    expect(tooLargeText(entry({ model: 'm', tried: 3, passed: 3, too_large: 2 }))).toBe('2 lessons were too long to send to it and used the built-in wording.');
  });
});
