import { create } from 'zustand';
import type {
  AuthUserProfile,
  SupportedLocale,
  TelemetrySnapshot,
  VoiceLanguageCode,
} from '../types/domain';
import { getTopicPreset } from '../lib/subjects';

const STORAGE_LOCALE_KEY = 'anuvad_locale';
const STORAGE_DARK_KEY = 'anuvad_classroom_dark';
const STORAGE_GUEST_KEY = 'anuvad_guest_profile';

function readInitialLocale(): SupportedLocale {
  const saved = typeof window !== 'undefined' ? window.localStorage.getItem(STORAGE_LOCALE_KEY) : null;
  if (saved === 'en' || saved === 'mr' || saved === 'hi') return saved;
  const envDefault = import.meta.env.VITE_DEFAULT_LOCALE;
  if (envDefault === 'mr' || envDefault === 'hi') return envDefault;
  return 'en';
}

function readInitialGuest(): AuthUserProfile | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = window.sessionStorage.getItem(STORAGE_GUEST_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as AuthUserProfile;
    if (parsed && parsed.isGuest && parsed.uid) return parsed;
  } catch {
    return null;
  }
  return null;
}

const DEFAULT_TELEMETRY: TelemetrySnapshot = {
  connectionHealth: 'disconnected',
  vadState: 'silence',
  vadProvider: 'silero-vad',
  noiseCancellation: 'deepfilternet3-onnx',
  noiseCancellationEnabled: true,
  denoiserAvgFrameMs: null,
  activeLanguage: 'mr-IN',
  partialTranscript: '',
  activeTurnId: 0,
  keytermsCount: 8,
  keytermsProviderMode: 'saaras-v4-native',
  sampleCount: 0,
  serverTtfaP50Ms: null,
  serverTtfaP95Ms: null,
  browserTtfaP50Ms: null,
  browserTtfaP95Ms: null,
  bargeInCutoffP50Ms: null,
  staleAudioEvents: 0,
  falseInterruptions: 0,
  lastError: null,
  recentTurns: [],
};

interface AppState {
  locale: SupportedLocale;
  voiceLanguage: VoiceLanguageCode;
  selectedTopicId: string;
  keyterms: string[];
  classroomDark: boolean;
  speakerVolume: number;
  selectedMicId: string;
  echoCancellation: boolean;
  noiseSuppression: boolean;
  deepFilterNetEnabled: boolean;
  authReady: boolean;
  user: AuthUserProfile | null;
  telemetry: TelemetrySnapshot;

  setLocale: (locale: SupportedLocale) => void;
  setVoiceLanguage: (lang: VoiceLanguageCode) => void;
  selectTopic: (topicId: string) => void;
  setKeyterms: (terms: string[]) => void;
  setClassroomDark: (dark: boolean) => void;
  setSpeakerVolume: (volume: number) => void;
  setSelectedMicId: (deviceId: string) => void;
  setAudioProcessing: (opts: {
    echoCancellation?: boolean;
    noiseSuppression?: boolean;
    deepFilterNetEnabled?: boolean;
  }) => void;
  setAuthUser: (user: AuthUserProfile | null) => void;
  setAuthReady: (ready: boolean) => void;
  startGuestSession: () => AuthUserProfile;
  clearAuthSession: () => void;
  updateTelemetry: (patch: Partial<TelemetrySnapshot>) => void;
}

const defaultPreset = getTopicPreset('newtons-laws');

export const useAppStore = create<AppState>((set) => ({
  locale: readInitialLocale(),
  voiceLanguage: 'mr-IN',
  selectedTopicId: defaultPreset.id,
  keyterms: [...defaultPreset.keyterms],
  classroomDark:
    typeof window !== 'undefined' && window.localStorage.getItem(STORAGE_DARK_KEY) === 'true',
  speakerVolume: 0.9,
  selectedMicId: 'default',
  echoCancellation: true,
  noiseSuppression: true,
  deepFilterNetEnabled: true,
  authReady: false,
  user: readInitialGuest(),
  telemetry: DEFAULT_TELEMETRY,

  setLocale: (locale) => {
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(STORAGE_LOCALE_KEY, locale);
    }
    set({ locale });
  },
  setVoiceLanguage: (voiceLanguage) =>
    set((state) => ({
      voiceLanguage,
      telemetry: { ...state.telemetry, activeLanguage: voiceLanguage },
    })),
  selectTopic: (topicId) => {
    const preset = getTopicPreset(topicId);
    set((state) => ({
      selectedTopicId: preset.id,
      keyterms: [...preset.keyterms],
      telemetry: { ...state.telemetry, keytermsCount: preset.keyterms.length },
    }));
  },
  setKeyterms: (terms) => {
    const cleaned = Array.from(
      new Set(
        terms
          .map((t) => t.trim().slice(0, 64))
          .filter(Boolean),
      ),
    ).slice(0, 50);
    set((state) => ({
      keyterms: cleaned,
      telemetry: { ...state.telemetry, keytermsCount: cleaned.length },
    }));
  },
  setClassroomDark: (classroomDark) => {
    if (typeof window !== 'undefined') {
      window.localStorage.setItem(STORAGE_DARK_KEY, String(classroomDark));
    }
    set({ classroomDark });
  },
  setSpeakerVolume: (speakerVolume) => set({ speakerVolume: Math.max(0, Math.min(1, speakerVolume)) }),
  setSelectedMicId: (selectedMicId) => set({ selectedMicId }),
  setAudioProcessing: (opts) =>
    set((state) => ({
      echoCancellation: opts.echoCancellation ?? state.echoCancellation,
      noiseSuppression: opts.noiseSuppression ?? state.noiseSuppression,
      deepFilterNetEnabled: opts.deepFilterNetEnabled ?? state.deepFilterNetEnabled,
    })),
  setAuthUser: (user) => set({ user, authReady: true }),
  setAuthReady: (authReady) => set({ authReady }),
  startGuestSession: () => {
    const guestId = `guest-${Math.random().toString(36).slice(2, 10)}`;
    const guest: AuthUserProfile = {
      uid: guestId,
      displayName: 'Guest Student (Demo)',
      email: null,
      photoURL: null,
      isGuest: true,
      idToken: null,
    };
    if (typeof window !== 'undefined') {
      window.sessionStorage.setItem(STORAGE_GUEST_KEY, JSON.stringify(guest));
    }
    set({ user: guest, authReady: true });
    return guest;
  },
  clearAuthSession: () => {
    if (typeof window !== 'undefined') {
      window.sessionStorage.removeItem(STORAGE_GUEST_KEY);
    }
    set({ user: null });
  },
  updateTelemetry: (patch) =>
    set((state) => ({ telemetry: { ...state.telemetry, ...patch } })),
}));
