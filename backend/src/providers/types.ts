import type { EducationLevel, LanguagePreference } from '../prompts/tutorSystemPrompt.js';
import type { ClassifiedError, ProviderId } from '../services/QuotaManager.js';

export type ProviderMode = 'auto' | 'gemini-only' | 'groq-only' | 'ollama-only';

export type ProviderConnectionState =
  | 'disconnected'
  | 'connecting'
  | 'ready'
  | 'reconnecting'
  | 'error';

export interface ProviderStatus {
  provider: ProviderId;
  model: string;
  state: ProviderConnectionState;
  connected: boolean;
  lastError: string | null;
  activeResponseId: string | null;
  generationId: number;
}

export interface SessionSettings {
  language: LanguagePreference;
  level: EducationLevel;
  subject: string;
  providerMode: ProviderMode;
  voiceName?: string;
}

export type TutorEvent =
  | { type: 'ready'; provider: ProviderId; model: string; resumed?: boolean }
  | { type: 'state'; provider: ProviderId; state: ProviderConnectionState }
  | {
      type: 'transcript';
      role: 'student' | 'tutor';
      text: string;
      delta?: string;
      isFinal: boolean;
      responseId?: string;
      generationId: number;
      interrupted?: boolean;
    }
  | {
      type: 'audio_chunk';
      provider: ProviderId;
      responseId: string;
      generationId: number;
      sampleRate: number;
      pcm: Buffer;
    }
  | {
      type: 'tts_chunk';
      provider: ProviderId;
      responseId: string;
      generationId: number;
      text: string;
      language: LanguagePreference;
      isFinalChunk: boolean;
    }
  | {
      type: 'turn_complete';
      provider: ProviderId;
      responseId: string;
      generationId: number;
      interrupted: boolean;
    }
  | {
      type: 'provider_interrupted';
      provider: ProviderId;
      responseId: string | null;
      generationId: number;
    }
  | {
      type: 'tool_activity';
      toolName: string;
      inputSummary: string;
      outputSummary: string;
      grounded?: boolean;
    }
  | {
      type: 'metrics';
      provider: ProviderId;
      model: string;
      sttLatencyMs?: number;
      ttftMs?: number;
      firstAudioLatencyMs?: number;
      eouToFirstAudioMs?: number;
      tokensUsed?: number;
    }
  | {
      type: 'provider_error';
      provider: ProviderId;
      classified: ClassifiedError;
      recoverable: boolean;
    };

export type TutorEventListener = (event: TutorEvent) => void;

export interface TutorProvider {
  connect(): Promise<void>;

  sendAudio(audio: ArrayBuffer): void;

  interrupt(responseId: string): Promise<void>;

  disconnect(): Promise<void>;

  getStatus(): ProviderStatus;

  // Extended capabilities for full-duplex turn management and context sync
  sendAudioStreamEnd(): void;
  sendTextTurn(text: string): Promise<void>;
  updateContext(settings: SessionSettings): Promise<void>;
  onEvent(listener: TutorEventListener): () => void;
}
