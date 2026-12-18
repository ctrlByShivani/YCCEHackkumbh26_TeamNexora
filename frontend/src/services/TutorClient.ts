import type {
  EducationLevel,
  LanguagePreference,
  ProviderId,
  ProviderMode,
  ProviderQuotaInfo,
} from '../types/tutor';

export const BINARY_FRAME_CLIENT_AUDIO = 0x01;
export const BINARY_FRAME_SERVER_AUDIO = 0x02;

export interface ServerAudioFrame {
  generationId: number;
  sampleRate: number;
  responseId: string;
  pcmBytes: Uint8Array;
}

export type ServerControlEvent =
  | {
      type: 'session_created';
      sessionId: string;
      maxDurationMinutes: number;
      quota: Record<ProviderId, ProviderQuotaInfo>;
      configDefaults: Record<string, number | boolean>;
    }
  | {
      type: 'provider_ready';
      provider: ProviderId;
      model: string;
      resumed?: boolean;
      quota?: Record<ProviderId, ProviderQuotaInfo>;
    }
  | { type: 'state'; provider: ProviderId; state: string }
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
      type: 'interrupt_ack';
      responseId: string;
      generationId: number;
      providerGenerationId: number;
    }
  | {
      type: 'provider_switched';
      from: ProviderId;
      to: ProviderId;
      model: string;
      reason: string;
    }
  | {
      type: 'all_providers_exhausted';
      message: string;
      geminiError: string | null;
      groqError: string | null;
    }
  | {
      type: 'provider_error';
      provider: ProviderId;
      classified: { category: string; message: string };
      recoverable: boolean;
      quota?: Record<ProviderId, ProviderQuotaInfo>;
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
      quota?: Record<ProviderId, ProviderQuotaInfo>;
    }
  | { type: 'pong'; clientTs: number; serverTs: number }
  | { type: 'conversation_reset' }
  | { type: 'session_limit_reached'; message: string }
  | { type: 'error'; code: string; message: string; quota?: Record<ProviderId, ProviderQuotaInfo> };

export function encodeClientAudioFrame(generationId: number, pcmInt16: Int16Array): ArrayBuffer {
  const byteLen = pcmInt16.byteLength;
  const buf = new ArrayBuffer(5 + byteLen);
  const view = new DataView(buf);
  view.setUint8(0, BINARY_FRAME_CLIENT_AUDIO);
  view.setUint32(1, generationId >>> 0, true);
  new Uint8Array(buf, 5).set(new Uint8Array(pcmInt16.buffer, pcmInt16.byteOffset, byteLen));
  return buf;
}

export function decodeServerAudioFrame(buffer: ArrayBuffer): ServerAudioFrame | null {
  if (buffer.byteLength < 10) return null;
  const view = new DataView(buffer);
  if (view.getUint8(0) !== BINARY_FRAME_SERVER_AUDIO) return null;
  const generationId = view.getUint32(1, true);
  const sampleRate = view.getUint32(5, true);
  const idLen = view.getUint8(9);
  if (10 + idLen > buffer.byteLength) return null;
  const responseId = new TextDecoder().decode(new Uint8Array(buffer, 10, idLen));
  const pcmBytes = new Uint8Array(buffer, 10 + idLen);
  return { generationId, sampleRate, responseId, pcmBytes };
}

export function resolveWebSocketUrl(): string {
  const explicit = import.meta.env.VITE_BACKEND_WS_URL as string | undefined;
  if (explicit) return explicit;
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${protocol}//${window.location.host}/ws/tutor`;
}

export class TutorWebSocketClient {
  private ws: WebSocket | null = null;
  private pingTimer: number | null = null;
  private jsonListeners = new Set<(event: ServerControlEvent) => void>();
  private audioListeners = new Set<(frame: ServerAudioFrame) => void>();
  private statusListeners = new Set<(status: 'disconnected' | 'connecting' | 'open' | 'error') => void>();

  public onEvent(listener: (event: ServerControlEvent) => void): () => void {
    this.jsonListeners.add(listener);
    return () => this.jsonListeners.delete(listener);
  }

  public onAudio(listener: (frame: ServerAudioFrame) => void): () => void {
    this.audioListeners.add(listener);
    return () => this.audioListeners.delete(listener);
  }

  public onStatus(
    listener: (status: 'disconnected' | 'connecting' | 'open' | 'error') => void
  ): () => void {
    this.statusListeners.add(listener);
    return () => this.statusListeners.delete(listener);
  }

  private emitStatus(status: 'disconnected' | 'connecting' | 'open' | 'error'): void {
    for (const l of this.statusListeners) l(status);
  }

  public connect(): Promise<void> {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      return Promise.resolve();
    }

    this.disconnect();
    this.emitStatus('connecting');

    return new Promise<void>((resolve, reject) => {
      const ws = new WebSocket(resolveWebSocketUrl());
      ws.binaryType = 'arraybuffer';
      this.ws = ws;
      let opened = false;

      ws.onopen = () => {
        opened = true;
        this.emitStatus('open');
        this.startHeartbeat();
        resolve();
      };

      ws.onmessage = (ev: MessageEvent) => {
        if (ev.data instanceof ArrayBuffer) {
          const decoded = decodeServerAudioFrame(ev.data);
          if (decoded) {
            for (const l of this.audioListeners) l(decoded);
          }
          return;
        }
        if (typeof ev.data === 'string') {
          try {
            const parsed = JSON.parse(ev.data) as ServerControlEvent;
            for (const l of this.jsonListeners) l(parsed);
          } catch {
            // Ignore invalid JSON frames
          }
        }
      };

      ws.onerror = () => {
        this.emitStatus('error');
        if (!opened) {
          reject(new Error('Failed to connect to Tutor AI backend WebSocket.'));
        }
      };

      ws.onclose = () => {
        this.stopHeartbeat();
        this.ws = null;
        this.emitStatus('disconnected');
      };
    });
  }

  private startHeartbeat(): void {
    this.stopHeartbeat();
    const sendPing = () => this.sendJson({ type: 'ping', clientTs: performance.now() });
    sendPing();
    this.pingTimer = window.setInterval(sendPing, 5000);
  }

  private stopHeartbeat(): void {
    if (this.pingTimer !== null) {
      clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
  }

  public sendJson(payload: Record<string, unknown>): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.ws.send(JSON.stringify(payload));
  }

  public sendAudioFrame(generationId: number, pcmInt16: Int16Array): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.ws.send(encodeClientAudioFrame(generationId, pcmInt16));
  }

  public startSession(settings: {
    language: LanguagePreference;
    level: EducationLevel;
    subject: string;
    providerMode: ProviderMode;
  }): void {
    this.sendJson({ type: 'start_session', settings });
  }

  public updateSettings(settings: Partial<{
    language: LanguagePreference;
    level: EducationLevel;
    subject: string;
    providerMode: ProviderMode;
  }>): void {
    this.sendJson({ type: 'update_settings', settings });
  }

  public disconnect(): void {
    this.stopHeartbeat();
    if (this.ws) {
      try {
        this.sendJson({ type: 'end_session' });
        this.ws.close(1000, 'Client ended session');
      } catch {
        // Ignore close errors
      }
      this.ws = null;
    }
    this.emitStatus('disconnected');
  }
}
