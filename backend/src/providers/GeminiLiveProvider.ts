import {
  GoogleGenAI,
  Modality,
  type LiveConnectConfig,
  type LiveServerMessage,
  type Session,
} from '@google/genai';
import crypto from 'node:crypto';
import type { AppConfig } from '../config/env.js';
import {
  buildTutorSystemInstruction,
  type LanguagePreference,
} from '../prompts/tutorSystemPrompt.js';
import type { ConversationService } from '../services/ConversationService.js';
import type { QuotaManager } from '../services/QuotaManager.js';
import type { TutorToolExecutor } from '../tools/toolExecutor.js';
import type {
  ProviderConnectionState,
  ProviderStatus,
  SessionSettings,
  TutorEvent,
  TutorEventListener,
  TutorProvider,
} from './types.js';

const LANGUAGE_TO_BCP47: Partial<Record<LanguagePreference, string>> = {
  en: 'en-US',
  hi: 'hi-IN',
  mr: 'mr-IN',
  hinglish: 'en-IN',
};

export class GeminiLiveProvider implements TutorProvider {
  private session: Session | null = null;
  private state: ProviderConnectionState = 'disconnected';
  private lastError: string | null = null;
  private listeners = new Set<TutorEventListener>();

  private activeResponseId: string | null = null;
  private generationId = 0;
  private cancelledResponseIds = new Set<string>();
  private cancelledToolCallIds = new Set<string>();
  private suppressUntilTurnBoundary = false;
  private suppressResetTimer: NodeJS.Timeout | null = null;

  private resumeHandle: string | null = null;
  private isConnecting = false;
  private intentionalDisconnect = false;
  private reconnectTimer: NodeJS.Timeout | null = null;
  private inactivityTimer: NodeJS.Timeout | null = null;
  private lastActivityAtMs = 0;

  private currentInputTranscript = '';
  private currentOutputTranscript = '';
  private eouMarkedAtMs: number | null = null;
  private firstAudioRecordedForTurn = false;
  private settings: SessionSettings;

  constructor(
    private readonly cfg: AppConfig,
    private readonly conversation: ConversationService,
    private readonly quota: QuotaManager,
    private readonly tools: TutorToolExecutor,
    initialSettings: SessionSettings
  ) {
    this.settings = { ...initialSettings };
  }

  public onEvent(listener: TutorEventListener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private emit(event: TutorEvent): void {
    for (const listener of this.listeners) {
      listener(event);
    }
  }

  private setState(next: ProviderConnectionState): void {
    this.state = next;
    this.emit({ type: 'state', provider: 'gemini', state: next });
  }

  public getStatus(): ProviderStatus {
    return {
      provider: 'gemini',
      model: this.cfg.GEMINI_LIVE_MODEL,
      state: this.state,
      connected: this.session !== null && this.state === 'ready',
      lastError: this.lastError,
      activeResponseId: this.activeResponseId,
      generationId: this.generationId,
    };
  }

  private buildConnectConfig(): LiveConnectConfig {
    const meta = this.conversation.getMetadata();
    const systemInstruction = buildTutorSystemInstruction({
      language: this.settings.language,
      level: this.settings.level,
      subject: this.settings.subject,
      sessionContextSummary: this.conversation.getContextSummary(),
      lastInterruptedPoint: this.conversation.getLastInterruptedPoint(),
    });

    const languageCode = LANGUAGE_TO_BCP47[meta.language];

    return {
      responseModalities: [Modality.AUDIO],
      systemInstruction,
      speechConfig: {
        voiceConfig: {
          prebuiltVoiceConfig: {
            voiceName: this.settings.voiceName || this.cfg.GEMINI_LIVE_VOICE || 'Aoede',
          },
        },
        ...(languageCode ? { languageCode } : {}),
      },
      inputAudioTranscription: {},
      outputAudioTranscription: {},
      contextWindowCompression: {
        slidingWindow: {},
      },
      sessionResumption: this.resumeHandle ? { handle: this.resumeHandle } : {},
      realtimeInputConfig: {
        automaticActivityDetection: {
          disabled: false,
          prefixPaddingMs: this.cfg.VAD_PRE_ROLL_MS,
          // Keep server silence timeout slightly generous so client-side intelligent endpointing
          // handles natural thinking pauses and triggers immediate turn completion via audioStreamEnd
          silenceDurationMs: Math.max(1400, this.cfg.VAD_ENDPOINT_MS * 2),
        },
      },
      tools: [
        {
          functionDeclarations: this.tools.getGeminiDeclarations(),
        },
      ],
    };
  }

  public async connect(): Promise<void> {
    if (!this.cfg.GEMINI_API_KEY) {
      const err = new Error('GEMINI_API_KEY is not configured in environment.');
      const classified = this.quota.recordError('gemini', err);
      this.lastError = classified.message;
      this.setState('error');
      this.emit({
        type: 'provider_error',
        provider: 'gemini',
        classified,
        recoverable: false,
      });
      throw err;
    }

    if (this.session && this.state === 'ready') return;
    if (this.isConnecting) return;

    this.isConnecting = true;
    this.intentionalDisconnect = false;
    this.clearTimers();
    this.setState(this.resumeHandle ? 'reconnecting' : 'connecting');

    try {
      const ai = new GoogleGenAI({
        apiKey: this.cfg.GEMINI_API_KEY,
        httpOptions: { apiVersion: 'v1beta' },
      });

      const wasResumed = Boolean(this.resumeHandle);
      const liveSession = await ai.live.connect({
        model: this.cfg.GEMINI_LIVE_MODEL,
        config: this.buildConnectConfig(),
        callbacks: {
          onopen: () => {
            this.lastActivityAtMs = performance.now();
          },
          onmessage: (msg: LiveServerMessage) => {
            void this.handleServerMessage(msg);
          },
          onerror: (errEvent: ErrorEvent) => {
            const msg = errEvent.message || 'Gemini Live WebSocket error';
            const classified = this.quota.recordError('gemini', new Error(msg));
            this.lastError = classified.message;
            this.emit({
              type: 'provider_error',
              provider: 'gemini',
              classified,
              recoverable: classified.retryable,
            });
          },
          onclose: (closeEvent: CloseEvent) => {
            this.session = null;
            this.clearTimers();
            if (this.intentionalDisconnect) {
              this.setState('disconnected');
              return;
            }

            const reason = closeEvent.reason || `WebSocket closed (${closeEvent.code})`;
            // 1008 = client inactivity timeout; reconnect seamlessly when needed
            if (closeEvent.code === 1008) {
              this.lastError = 'Idle timeout reached; ready to resume on next speech.';
              this.setState('disconnected');
              return;
            }

            const classified = this.quota.recordError(
              'gemini',
              new Error(`Gemini Live closed (${closeEvent.code}): ${reason}`)
            );
            this.lastError = classified.message;
            this.setState('error');
            this.emit({
              type: 'provider_error',
              provider: 'gemini',
              classified,
              recoverable: classified.retryable && this.quota.isUsable('gemini'),
            });
          },
        },
      });

      this.session = liveSession;
      this.lastError = null;
      this.quota.recordSuccess('gemini');
      this.setState('ready');
      this.emit({
        type: 'ready',
        provider: 'gemini',
        model: this.cfg.GEMINI_LIVE_MODEL,
        resumed: wasResumed,
      });
      this.startInactivityGuard();
    } catch (err) {
      const classified = this.quota.recordError('gemini', err);
      this.lastError = classified.message;
      this.setState('error');
      this.emit({
        type: 'provider_error',
        provider: 'gemini',
        classified,
        recoverable: classified.retryable,
      });
      throw err;
    } finally {
      this.isConnecting = false;
    }
  }

  private startInactivityGuard(): void {
    this.clearTimers();
    this.lastActivityAtMs = performance.now();
    // Gemini Live closes idle connections at 120s without GoAway; proactively refresh/pause at 95s
    this.inactivityTimer = setInterval(() => {
      if (!this.session || this.state !== 'ready') return;
      const idleMs = performance.now() - this.lastActivityAtMs;
      if (idleMs > 95_000 && !this.activeResponseId) {
        // Send a short silent 100ms 16kHz PCM heartbeat ONLY if idle to keep active tutoring session alive
        // without triggering speech; only 3200 bytes once every ~95 seconds.
        const silence = Buffer.alloc(3200);
        this.session.sendRealtimeInput({
          audio: {
            data: silence.toString('base64'),
            mimeType: 'audio/pcm;rate=16000',
          },
        });
        this.lastActivityAtMs = performance.now();
      }
    }, 15_000);
  }

  private clearTimers(): void {
    if (this.inactivityTimer) {
      clearInterval(this.inactivityTimer);
      this.inactivityTimer = null;
    }
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.suppressResetTimer) {
      clearTimeout(this.suppressResetTimer);
      this.suppressResetTimer = null;
    }
  }

  public sendAudio(audio: ArrayBuffer): void {
    if (!this.session || this.state !== 'ready') {
      return;
    }
    const buf = Buffer.from(audio);
    if (buf.byteLength === 0) return;
    this.lastActivityAtMs = performance.now();
    this.session.sendRealtimeInput({
      audio: {
        data: buf.toString('base64'),
        mimeType: 'audio/pcm;rate=16000',
      },
    });
  }

  public sendAudioStreamEnd(): void {
    if (!this.session || this.state !== 'ready') return;
    this.lastActivityAtMs = performance.now();
    this.eouMarkedAtMs = performance.now();
    this.firstAudioRecordedForTurn = false;
    this.suppressUntilTurnBoundary = false;
    if (this.suppressResetTimer) {
      clearTimeout(this.suppressResetTimer);
      this.suppressResetTimer = null;
    }
    this.session.sendRealtimeInput({ audioStreamEnd: true });
  }

  public async sendTextTurn(text: string): Promise<void> {
    const clean = text.trim();
    if (!clean) return;
    if (!this.session || this.state !== 'ready') {
      await this.connect();
    }
    if (!this.session) throw new Error('Gemini Live session failed to connect.');

    this.lastActivityAtMs = performance.now();
    this.eouMarkedAtMs = performance.now();
    this.firstAudioRecordedForTurn = false;
    this.suppressUntilTurnBoundary = false;
    if (this.suppressResetTimer) {
      clearTimeout(this.suppressResetTimer);
      this.suppressResetTimer = null;
    }
    this.conversation.addStudentTurn(crypto.randomUUID(), clean);
    this.emit({
      type: 'transcript',
      role: 'student',
      text: clean,
      isFinal: true,
      generationId: this.generationId,
    });

    this.session.sendClientContent({
      turns: [{ role: 'user', parts: [{ text: clean }] }],
      turnComplete: true,
    });
  }

  public async interrupt(responseId: string): Promise<void> {
    if (responseId) {
      this.cancelledResponseIds.add(responseId);
      if (this.cancelledResponseIds.size > 100) {
        const first = this.cancelledResponseIds.values().next().value;
        if (first) this.cancelledResponseIds.delete(first);
      }
    }

    this.generationId += 1;

    if (this.activeResponseId === responseId || this.activeResponseId !== null) {
      const targetId = this.activeResponseId ?? responseId;
      if (targetId) {
        this.cancelledResponseIds.add(targetId);
      }
      this.activeResponseId = null;
      this.currentOutputTranscript = '';
      this.firstAudioRecordedForTurn = false;
      this.suppressUntilTurnBoundary = true;
      if (this.suppressResetTimer) clearTimeout(this.suppressResetTimer);
      this.suppressResetTimer = setTimeout(() => {
        this.suppressUntilTurnBoundary = false;
        this.suppressResetTimer = null;
      }, 650);
    }
  }

  public async updateContext(settings: SessionSettings): Promise<void> {
    this.settings = { ...settings };
    this.conversation.updateMetadata({
      language: settings.language,
      level: settings.level,
      subject: settings.subject,
    });

    if (this.session && this.state === 'ready') {
      const updatedInstruction = buildTutorSystemInstruction({
        language: settings.language,
        level: settings.level,
        subject: settings.subject,
        sessionContextSummary: this.conversation.getContextSummary(),
        lastInterruptedPoint: this.conversation.getLastInterruptedPoint(),
      });
      this.session.sendContextUpdate({
        systemInstruction: updatedInstruction,
      });
    }
  }

  private ensureActiveResponseId(): string {
    if (!this.activeResponseId) {
      this.activeResponseId = `gem_${Date.now()}_${++this.generationId}`;
      this.currentOutputTranscript = '';
      this.firstAudioRecordedForTurn = false;
    }
    return this.activeResponseId;
  }

  private parsePcmSampleRate(mimeType?: string): number {
    if (!mimeType) return 24000;
    const match = /rate=(\d+)/i.exec(mimeType);
    if (match) {
      const parsed = Number(match[1]);
      if (Number.isFinite(parsed) && parsed >= 8000 && parsed <= 48000) {
        return parsed;
      }
    }
    return 24000;
  }

  private async handleServerMessage(msg: LiveServerMessage): Promise<void> {
    if (msg.sessionResumptionUpdate?.resumable && msg.sessionResumptionUpdate.newHandle) {
      this.resumeHandle = msg.sessionResumptionUpdate.newHandle;
    }

    if (msg.goAway) {
      // Proactively reconnect with sessionResumption handle before server closes
      if (!this.reconnectTimer && !this.intentionalDisconnect) {
        this.reconnectTimer = setTimeout(() => {
          this.reconnectTimer = null;
          void this.reconnectWithResumption();
        }, 250);
      }
    }

    if (msg.usageMetadata?.totalTokenCount) {
      this.quota.recordSuccess('gemini', msg.usageMetadata.totalTokenCount);
      this.emit({
        type: 'metrics',
        provider: 'gemini',
        model: this.cfg.GEMINI_LIVE_MODEL,
        tokensUsed: msg.usageMetadata.totalTokenCount,
      });
    }

    if (msg.toolCallCancellation?.ids) {
      for (const id of msg.toolCallCancellation.ids) {
        this.cancelledToolCallIds.add(id);
      }
    }

    if (msg.toolCall?.functionCalls?.length && this.session) {
      const functionResponses = [];
      for (const fc of msg.toolCall.functionCalls) {
        if (!fc.name || !fc.id || this.cancelledToolCallIds.has(fc.id)) continue;
        const result = await this.tools.execute(fc.name, fc.args as Record<string, unknown>);
        this.emit({
          type: 'tool_activity',
          toolName: result.toolName,
          inputSummary: result.inputSummary,
          outputSummary: result.outputSummary,
          grounded: result.grounded,
        });
        functionResponses.push({
          id: fc.id,
          name: fc.name,
          response: result.payload,
        });
      }

      if (functionResponses.length > 0 && this.session) {
        this.session.sendToolResponse({ functionResponses });
      }
    }

    const sc = msg.serverContent;
    if (!sc) return;

    if (sc.interimInputTranscription?.text) {
      this.emit({
        type: 'transcript',
        role: 'student',
        text: sc.interimInputTranscription.text,
        isFinal: false,
        generationId: this.generationId,
      });
    }

    if (sc.inputTranscription?.text) {
      const delta = sc.inputTranscription.text;
      this.currentInputTranscript = this.mergeTranscriptText(this.currentInputTranscript, delta);
      this.emit({
        type: 'transcript',
        role: 'student',
        text: this.currentInputTranscript,
        delta,
        isFinal: false,
        generationId: this.generationId,
      });
    }

    if (sc.interrupted) {
      this.suppressUntilTurnBoundary = false;
      if (this.suppressResetTimer) {
        clearTimeout(this.suppressResetTimer);
        this.suppressResetTimer = null;
      }
      const interruptedId = this.activeResponseId;
      if (interruptedId) {
        this.cancelledResponseIds.add(interruptedId);
      }
      this.activeResponseId = null;
      this.currentOutputTranscript = '';
      this.firstAudioRecordedForTurn = false;
      this.emit({
        type: 'provider_interrupted',
        provider: 'gemini',
        responseId: interruptedId,
        generationId: this.generationId,
      });
      return;
    }

    // Drop trailing chunks of a locally-interrupted turn until Gemini reaches turnComplete/interrupted
    if (this.suppressUntilTurnBoundary) {
      if (sc.turnComplete) {
        this.suppressUntilTurnBoundary = false;
        if (this.suppressResetTimer) {
          clearTimeout(this.suppressResetTimer);
          this.suppressResetTimer = null;
        }
      }
      return;
    }

    // Finalize any accumulated student input transcript when model begins or completes response
    if ((sc.modelTurn || sc.outputTranscription) && this.currentInputTranscript.trim()) {
      const finalStudentText = this.currentInputTranscript.trim();
      this.currentInputTranscript = '';
      this.conversation.addStudentTurn(crypto.randomUUID(), finalStudentText);
      this.emit({
        type: 'transcript',
        role: 'student',
        text: finalStudentText,
        isFinal: true,
        generationId: this.generationId,
      });
    }

    if (sc.modelTurn?.parts?.length) {
      const responseId = this.ensureActiveResponseId();
      if (!this.cancelledResponseIds.has(responseId)) {
        for (const part of sc.modelTurn.parts) {
          if (part.inlineData?.data) {
            const pcm = Buffer.from(part.inlineData.data, 'base64');
            const sampleRate = this.parsePcmSampleRate(part.inlineData.mimeType);

            if (!this.firstAudioRecordedForTurn) {
              this.firstAudioRecordedForTurn = true;
              if (this.eouMarkedAtMs !== null) {
                const eouLatency = Math.round(performance.now() - this.eouMarkedAtMs);
                this.eouMarkedAtMs = null;
                this.emit({
                  type: 'metrics',
                  provider: 'gemini',
                  model: this.cfg.GEMINI_LIVE_MODEL,
                  firstAudioLatencyMs: eouLatency,
                  eouToFirstAudioMs: eouLatency,
                });
              }
            }

            this.emit({
              type: 'audio_chunk',
              provider: 'gemini',
              responseId,
              generationId: this.generationId,
              sampleRate,
              pcm,
            });
          } else if (part.text && !part.thought) {
            this.currentOutputTranscript = this.mergeTranscriptText(
              this.currentOutputTranscript,
              part.text
            );
            this.emit({
              type: 'transcript',
              role: 'tutor',
              text: this.currentOutputTranscript,
              delta: part.text,
              isFinal: false,
              responseId,
              generationId: this.generationId,
            });
          }
        }
      }
    }

    if (sc.outputTranscription?.text) {
      const responseId = this.ensureActiveResponseId();
      if (!this.cancelledResponseIds.has(responseId)) {
        const delta = sc.outputTranscription.text;
        this.currentOutputTranscript = this.mergeTranscriptText(
          this.currentOutputTranscript,
          delta
        );
        this.emit({
          type: 'transcript',
          role: 'tutor',
          text: this.currentOutputTranscript,
          delta,
          isFinal: false,
          responseId,
          generationId: this.generationId,
        });
      }
    }

    if (sc.turnComplete) {
      const finishedId = this.activeResponseId;
      const finalTutorText = this.currentOutputTranscript.trim();
      const wasCancelled = finishedId ? this.cancelledResponseIds.has(finishedId) : false;

      if (finishedId && finalTutorText && !wasCancelled) {
        this.emit({
          type: 'transcript',
          role: 'tutor',
          text: finalTutorText,
          isFinal: true,
          responseId: finishedId,
          generationId: this.generationId,
        });
      }

      if (finishedId) {
        this.emit({
          type: 'turn_complete',
          provider: 'gemini',
          responseId: finishedId,
          generationId: this.generationId,
          interrupted: wasCancelled,
        });
      }

      this.activeResponseId = null;
      this.currentOutputTranscript = '';
      this.firstAudioRecordedForTurn = false;
    }
  }

  private mergeTranscriptText(existing: string, incoming: string): string {
    if (!existing) return incoming;
    if (!incoming) return existing;
    if (incoming.startsWith(existing)) return incoming;
    const needsSpace =
      !existing.endsWith(' ') &&
      !incoming.startsWith(' ') &&
      !/^[,.;!?।]/.test(incoming);
    return needsSpace ? `${existing} ${incoming}` : `${existing}${incoming}`;
  }

  private async reconnectWithResumption(): Promise<void> {
    if (this.intentionalDisconnect) return;
    const oldSession = this.session;
    this.session = null;
    this.clearTimers();
    if (oldSession) {
      try {
        oldSession.close();
      } catch {
        // Ignore close errors on old socket
      }
    }
    await this.connect();
  }

  public async disconnect(): Promise<void> {
    this.intentionalDisconnect = true;
    this.clearTimers();
    this.activeResponseId = null;
    this.currentInputTranscript = '';
    this.currentOutputTranscript = '';
    if (this.session) {
      try {
        this.session.close();
      } catch {
        // Ignore socket shutdown errors
      }
      this.session = null;
    }
    this.setState('disconnected');
  }
}
