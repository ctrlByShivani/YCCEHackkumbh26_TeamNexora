import type {
  EvalRunSummary,
  TelemetrySnapshot,
  VoiceLanguageCode,
} from '../types/domain';

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000').replace(/\/+$/, '');

export interface LiveKitTokenRequest {
  language: VoiceLanguageCode;
  topicId: string;
  keyterms: string[];
  guestMode: boolean;
  guestId?: string;
}

export interface LiveKitTokenResponse {
  token: string;
  serverUrl: string;
  roomName: string;
  participantIdentity: string;
  expiresInSeconds: number;
  voiceMode: 'livekit' | 'setup-required';
  providerInfo: {
    stt: string;
    tts: string;
    llm: string;
    keytermsSupported: boolean;
    agentConfigured: boolean;
  };
}

export interface BackendHealthResponse {
  status: 'ok' | 'degraded';
  livekitConfigured: boolean;
  sarvamConfigured: boolean;
  firebaseAdminConfigured: boolean;
  guestModeAllowed: boolean;
  models: {
    stt: string;
    tts: string;
    llm: string;
    noiseCancellation?: string;
    vad?: string;
  };
  limitations: string[];
}

async function apiFetch<T>(path: string, init?: RequestInit, idToken?: string | null): Promise<T> {
  const headers = new Headers(init?.headers ?? {});
  headers.set('Content-Type', 'application/json');
  if (idToken) {
    headers.set('Authorization', `Bearer ${idToken}`);
  }
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // keep status error
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export function fetchBackendHealth(): Promise<BackendHealthResponse> {
  return apiFetch<BackendHealthResponse>('/api/health');
}

export function mintLiveKitToken(
  payload: LiveKitTokenRequest,
  idToken?: string | null,
): Promise<LiveKitTokenResponse> {
  return apiFetch<LiveKitTokenResponse>(
    '/api/livekit/token',
    { method: 'POST', body: JSON.stringify(payload) },
    idToken,
  );
}

export function updateRoomKeyterms(
  roomName: string,
  keyterms: string[],
  idToken?: string | null,
): Promise<{ accepted: number; roomName: string }> {
  return apiFetch<{ accepted: number; roomName: string }>(
    '/api/session/keyterms',
    { method: 'POST', body: JSON.stringify({ roomName, keyterms }) },
    idToken,
  );
}

export function updateRoomNoiseCancellation(
  roomName: string,
  enabled: boolean,
  idToken?: string | null,
): Promise<{ roomName: string; enabled: boolean; dispatched: boolean }> {
  return apiFetch<{ roomName: string; enabled: boolean; dispatched: boolean }>(
    '/api/session/noise-cancellation',
    { method: 'POST', body: JSON.stringify({ roomName, enabled }) },
    idToken,
  );
}

export function fetchTelemetrySnapshot(roomName?: string): Promise<TelemetrySnapshot> {
  const query = roomName ? `?room_name=${encodeURIComponent(roomName)}` : '';
  return apiFetch<TelemetrySnapshot>(`/api/telemetry${query}`);
}

export function postBrowserTelemetry(
  payload: {
    roomName: string;
    turnId: number;
    browserAudibleTtfaMs?: number;
    bargeInCutoffMs?: number;
    staleAudioDropped?: number;
  },
  idToken?: string | null,
): Promise<{ recorded: boolean }> {
  return apiFetch<{ recorded: boolean }>(
    '/api/telemetry/client',
    { method: 'POST', body: JSON.stringify(payload) },
    idToken,
  );
}

export interface EvalRunProgress {
  runId: string;
  status: 'running' | 'completed' | 'failed';
  completed: number;
  total: number;
  summary: EvalRunSummary | null;
  error: string | null;
}

export function startEvaluationRun(params: {
  seed: number;
  snrDb: number;
  mode: 'dry-run' | 'live-sarvam';
  noiseCancellation: 'deepfilternet' | 'none';
}): Promise<{ runId: string }> {
  return apiFetch<{ runId: string }>('/api/evaluation/run', {
    method: 'POST',
    body: JSON.stringify(params),
  });
}

export function fetchEvaluationStatus(runId: string): Promise<EvalRunProgress> {
  return apiFetch<EvalRunProgress>(`/api/evaluation/status/${encodeURIComponent(runId)}`);
}
