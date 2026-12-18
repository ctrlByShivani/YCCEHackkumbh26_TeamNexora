import { act, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DiagnosticsPanel } from '../components/DiagnosticsPanel';
import { SettingsPanel } from '../components/SettingsPanel';
import { TutorWebSocketClient } from '../services/TutorClient';
import type {
  DiagnosticsSnapshot,
  ProviderId,
  ProviderQuotaInfo,
  SessionSettings,
} from '../types/tutor';
import { getProviderLabel, usesLocalTts } from '../utils/providerDisplay';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let root: ReturnType<typeof createRoot> | null = null;
let container: HTMLDivElement | null = null;

function render(element: ReactNode): HTMLDivElement {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => root?.render(element));
  return container;
}

function makeQuota(provider: ProviderId): ProviderQuotaInfo {
  return {
    provider,
    available: true,
    exhausted: false,
    cooldownUntilMs: null,
    consecutiveErrors: 0,
    lastError: null,
    lastErrorCategory: null,
    remainingRequests: provider === 'ollama' ? null : 20,
    limitRequests: provider === 'ollama' ? null : 100,
    remainingTokens: provider === 'ollama' ? null : 2000,
    limitTokens: provider === 'ollama' ? null : 10000,
    resetRequests: null,
    resetTokens: null,
    sessionTokensUsed: 0,
  };
}

function makeDiagnostics(sttReported: boolean): DiagnosticsSnapshot {
  const emptyStats = { count: 0, lastMs: null, p50Ms: null, p95Ms: null, maxMs: null };
  return {
    activeProvider: 'ollama',
    activeModel: 'lfm3:1.7b',
    wsStatus: 'open',
    rttMs: null,
    vadProbability: 0,
    micRms: 0,
    outputRms: 0,
    noiseFloor: 0.005,
    gateOpen: false,
    playbackBufferMs: 0,
    sttLatencyMs: sttReported ? 120 : null,
    sttProvider: sttReported ? 'groq' : null,
    sttModel: sttReported ? 'whisper-large-v3-turbo' : null,
    ttftMs: null,
    firstAudioLatencyMs: null,
    eouToFirstAudioMs: null,
    interruptionLatencyMs: null,
    localCancellationMs: null,
    interruptionStats: emptyStats,
    firstAudioStats: emptyStats,
    eouStats: emptyStats,
    audioChunksDiscarded: 0,
    providerErrors: [],
    quota: {
      gemini: makeQuota('gemini'),
      groq: makeQuota('groq'),
      ollama: makeQuota('ollama'),
    },
    appliedAudioSettings: null,
    voiceLockStatus: 'disabled',
    voiceLockSimilarity: null,
    ttsEngine: 'Kokoro',
    ttsNotice: null,
  };
}

const settings: SessionSettings = {
  language: 'auto',
  level: 'general',
  subject: '',
  providerMode: 'auto',
  noiseCancellation: true,
  noiseStrength: 'standard',
  autoGainControl: true,
  voiceLockEnabled: false,
  voiceLockThreshold: 0.58,
  speechSpeed: 1,
  theme: 'dark',
};

class MockWebSocket {
  public static readonly OPEN = 1;
  public static instance: MockWebSocket;
  public readyState = MockWebSocket.OPEN;
  public binaryType: BinaryType = 'arraybuffer';
  public onopen: ((event: Event) => void) | null = null;
  public onclose: ((event: CloseEvent) => void) | null = null;
  public onerror: ((event: Event) => void) | null = null;
  public onmessage: ((event: MessageEvent) => void) | null = null;
  public sent: string[] = [];

  constructor(_url: string) {
    MockWebSocket.instance = this;
    queueMicrotask(() => this.onopen?.(new Event('open')));
  }

  public send(data: string | ArrayBuffer | Blob): void {
    if (typeof data === 'string') this.sent.push(data);
  }

  public close(): void {
    this.readyState = 3;
    this.onclose?.(new CloseEvent('close'));
  }
}

afterEach(() => {
  act(() => root?.unmount());
  root = null;
  container = null;
  document.body.innerHTML = '';
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('Ollama frontend provider support', () => {
  it('uses accurate labels and selects local TTS for Groq and Ollama only', () => {
    expect(getProviderLabel('gemini')).toBe('Gemini Live');
    expect(getProviderLabel('groq')).toBe('Groq');
    expect(getProviderLabel('ollama')).toBe('Ollama Local');
    expect(usesLocalTts('gemini')).toBe(false);
    expect(usesLocalTts('groq')).toBe(true);
    expect(usesLocalTts('ollama')).toBe(true);
  });

  it('offers accurate provider modes and emits the selected Ollama-only mode', () => {
    const onUpdate = vi.fn();
    const view = render(
      <SettingsPanel
        open
        settings={settings}
        voiceLockEnrolling={false}
        voiceLockProfileMeta={{ enrolled: false }}
        isDark
        onClose={vi.fn()}
        onUpdate={onUpdate}
        onEnrollVoiceLock={vi.fn()}
        onDeleteVoiceProfile={vi.fn()}
      />
    );
    const providerSelect = Array.from(view.querySelectorAll('select')).find((select) =>
      Array.from(select.options).some((option) => option.value === 'ollama-only')
    );
    expect(providerSelect).toBeDefined();
    expect(Array.from(providerSelect!.options).map((option) => option.textContent)).toEqual([
      'Auto (configured backend routing)',
      'Gemini Live',
      'Groq',
      'Ollama Local',
    ]);

    act(() => {
      providerSelect!.value = 'ollama-only';
      providerSelect!.dispatchEvent(new Event('change', { bubbles: true }));
    });
    expect(onUpdate).toHaveBeenCalledWith({ providerMode: 'ollama-only' });
    expect(view.textContent).toContain('on-device Whisper transcription');
  });

  it('sends Ollama-only selection in start-session and settings-update WebSocket messages', async () => {
    vi.stubGlobal('WebSocket', MockWebSocket);
    const client = new TutorWebSocketClient();
    await client.connect();
    client.startSession({
      language: 'en',
      level: 'general',
      subject: '',
      providerMode: 'ollama-only',
    });
    client.updateSettings({ providerMode: 'ollama-only' });

    const messages = MockWebSocket.instance.sent.map((message) => JSON.parse(message) as {
      type: string;
      settings?: { providerMode?: string };
    });
    expect(messages.find((message) => message.type === 'start_session')?.settings?.providerMode)
      .toBe('ollama-only');
    expect(messages.find((message) => message.type === 'update_settings')?.settings?.providerMode)
      .toBe('ollama-only');
    client.disconnect();
  });

  it('shows active Ollama, all provider quotas, and reported Groq cloud STT separately', () => {
    const view = render(
      <DiagnosticsPanel diagnostics={makeDiagnostics(true)} isDark />
    );
    const header = Array.from(view.querySelectorAll('button')).find((button) =>
      button.textContent?.includes('LLM:')
    );
    expect(header?.textContent).toContain('LLM: Ollama Local · lfm3:1.7b');
    act(() => header?.click());

    expect(view.textContent).toContain('Gemini Live (Cloud)');
    expect(view.textContent).toContain('Groq (Cloud)');
    expect(view.textContent).toContain('Ollama Local (Local)');
    expect(view.textContent).toContain('Groq (Cloud) · whisper-large-v3-turbo');
  });

  it('does not invent an STT provider before the backend reports one', () => {
    const view = render(
      <DiagnosticsPanel diagnostics={makeDiagnostics(false)} isDark />
    );
    const header = Array.from(view.querySelectorAll('button')).find((button) =>
      button.textContent?.includes('LLM:')
    );
    act(() => header?.click());
    expect(view.textContent).toContain('Not reported by backend');
  });
});
