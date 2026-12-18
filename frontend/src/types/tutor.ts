export type LanguagePreference = 'auto' | 'en' | 'hi' | 'mr' | 'hinglish';
export type EducationLevel = 'school' | 'college' | 'general';
export type ProviderMode = 'auto' | 'gemini-only' | 'groq-only' | 'ollama-only';
export type NoiseSuppressionStrength = 'off' | 'standard' | 'aggressive';
export const PROVIDER_IDS = ['gemini', 'groq', 'ollama'] as const;
export type ProviderId = (typeof PROVIDER_IDS)[number];

export type TutorState =
  | 'IDLE'
  | 'CONNECTING'
  | 'LISTENING'
  | 'PROCESSING'
  | 'SPEAKING'
  | 'INTERRUPTED'
  | 'RECONNECTING'
  | 'SWITCHING_PROVIDER'
  | 'MUTED'
  | 'RATE_LIMITED'
  | 'ERROR'
  | 'DISCONNECTED';

export interface SessionSettings {
  language: LanguagePreference;
  level: EducationLevel;
  subject: string;
  providerMode: ProviderMode;
  noiseCancellation: boolean;
  noiseStrength: NoiseSuppressionStrength;
  autoGainControl: boolean;
  voiceLockEnabled: boolean;
  voiceLockThreshold: number;
  speechSpeed: number;
  theme: 'light' | 'dark';
}

export interface TranscriptEntry {
  id: string;
  role: 'student' | 'tutor' | 'system';
  text: string;
  isFinal: boolean;
  interrupted?: boolean;
  provider?: ProviderId;
  timestampMs: number;
  toolNote?: string;
}

export interface ProviderQuotaInfo {
  provider: ProviderId;
  available: boolean;
  exhausted: boolean;
  cooldownUntilMs: number | null;
  consecutiveErrors: number;
  lastError: string | null;
  lastErrorCategory: string | null;
  remainingRequests: number | null;
  limitRequests: number | null;
  remainingTokens: number | null;
  limitTokens: number | null;
  resetRequests: string | null;
  resetTokens: string | null;
  sessionTokensUsed: number;
}

export interface LatencyPercentileStats {
  count: number;
  lastMs: number | null;
  p50Ms: number | null;
  p95Ms: number | null;
  maxMs: number | null;
}

export interface DiagnosticsSnapshot {
  activeProvider: ProviderId | null;
  activeModel: string;
  wsStatus: 'disconnected' | 'connecting' | 'open' | 'reconnecting' | 'error';
  rttMs: number | null;
  vadProbability: number;
  micRms: number;
  outputRms: number;
  noiseFloor: number;
  gateOpen: boolean;
  playbackBufferMs: number;
  sttLatencyMs: number | null;
  sttProvider: ProviderId | null;
  sttModel: string | null;
  ttftMs: number | null;
  firstAudioLatencyMs: number | null;
  eouToFirstAudioMs: number | null;
  interruptionLatencyMs: number | null;
  localCancellationMs: number | null;
  interruptionStats: LatencyPercentileStats;
  firstAudioStats: LatencyPercentileStats;
  eouStats: LatencyPercentileStats;
  audioChunksDiscarded: number;
  providerErrors: string[];
  quota: Record<ProviderId, ProviderQuotaInfo> | null;
  appliedAudioSettings: {
    echoCancellation?: boolean;
    noiseSuppression?: boolean;
    autoGainControl?: boolean;
    sampleRate?: number;
  } | null;
  voiceLockStatus: 'disabled' | 'unenrolled' | 'loading' | 'ready' | 'verified' | 'rejected' | 'error';
  voiceLockSimilarity: number | null;
  ttsEngine: string;
  ttsNotice: string | null;
}
