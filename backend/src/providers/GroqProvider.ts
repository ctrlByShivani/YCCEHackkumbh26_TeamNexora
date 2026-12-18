import Groq, { toFile } from 'groq-sdk';
import crypto from 'node:crypto';
import type { AppConfig } from '../config/env.js';
import {
  buildTutorSystemInstruction,
  type LanguagePreference,
} from '../prompts/tutorSystemPrompt.js';
import type { ConversationService } from '../services/ConversationService.js';
import type { QuotaManager } from '../services/QuotaManager.js';
import type { TutorToolExecutor } from '../tools/toolExecutor.js';
import { SentenceChunker } from '../utils/sentenceChunker.js';
import { encodePcm16ToWav } from '../utils/wav.js';
import type {
  ProviderConnectionState,
  ProviderStatus,
  SessionSettings,
  TutorEvent,
  TutorEventListener,
  TutorProvider,
} from './types.js';

const MAX_UTTERANCE_AUDIO_BYTES = 16000 * 2 * 60; // 60s max buffered utterance @ 16kHz 16-bit mono
const MIN_UTTERANCE_AUDIO_BYTES = 16000 * 2 * 0.15; // Ignore sub-150ms blips

const WHISPER_LANGUAGE_HINT: Partial<Record<LanguagePreference, string>> = {
  en: 'en',
  hi: 'hi',
  mr: 'mr',
};

export class GroqProvider implements TutorProvider {
  private client: Groq | null = null;
  private state: ProviderConnectionState = 'disconnected';
  private lastError: string | null = null;
  private listeners = new Set<TutorEventListener>();

  private activeModel: string;
  private activeResponseId: string | null = null;
  private generationId = 0;
  private activeAbortController: AbortController | null = null;
  private audioBufferChunks: Buffer[] = [];
  private bufferedAudioBytes = 0;
  private settings: SessionSettings;

  constructor(
    private readonly cfg: AppConfig,
    private readonly conversation: ConversationService,
    private readonly quota: QuotaManager,
    private readonly tools: TutorToolExecutor,
    initialSettings: SessionSettings
  ) {
    this.activeModel = cfg.GROQ_LLM_MODEL;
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
    this.emit({ type: 'state', provider: 'groq', state: next });
  }

  public getStatus(): ProviderStatus {
    return {
      provider: 'groq',
      model: this.activeModel,
      state: this.state,
      connected: this.client !== null && this.state === 'ready',
      lastError: this.lastError,
      activeResponseId: this.activeResponseId,
      generationId: this.generationId,
    };
  }

  public async connect(): Promise<void> {
    if (!this.cfg.GROQ_API_KEY) {
      const err = new Error('GROQ_API_KEY is not configured in environment.');
      const classified = this.quota.recordError('groq', err);
      this.lastError = classified.message;
      this.setState('error');
      this.emit({
        type: 'provider_error',
        provider: 'groq',
        classified,
        recoverable: false,
      });
      throw err;
    }

    this.setState('connecting');
    this.client = new Groq({ apiKey: this.cfg.GROQ_API_KEY });
    this.activeModel = this.cfg.GROQ_LLM_MODEL;
    this.lastError = null;
    this.setState('ready');
    this.emit({
      type: 'ready',
      provider: 'groq',
      model: this.activeModel,
    });
  }

  public sendAudio(audio: ArrayBuffer): void {
    if (this.state !== 'ready') return;
    const chunk = Buffer.from(audio);
    if (chunk.byteLength === 0) return;

    if (this.bufferedAudioBytes + chunk.byteLength > MAX_UTTERANCE_AUDIO_BYTES) {
      return;
    }
    this.audioBufferChunks.push(chunk);
    this.bufferedAudioBytes += chunk.byteLength;
  }

  public sendAudioStreamEnd(): void {
    if (this.state !== 'ready' || !this.client) {
      this.clearAudioBuffer();
      return;
    }

    const chunks = this.audioBufferChunks;
    const totalBytes = this.bufferedAudioBytes;
    this.clearAudioBuffer();

    if (totalBytes < MIN_UTTERANCE_AUDIO_BYTES) {
      return;
    }

    void this.processSpokenUtterance(chunks);
  }

  private clearAudioBuffer(): void {
    this.audioBufferChunks = [];
    this.bufferedAudioBytes = 0;
  }

  public async sendTextTurn(text: string): Promise<void> {
    const clean = text.trim();
    if (!clean) return;
    if (!this.client || this.state !== 'ready') {
      await this.connect();
    }

    this.cancelInFlight();
    const myGenId = this.generationId;
    const responseId = `groq_${Date.now()}_${myGenId}`;
    this.activeResponseId = responseId;

    const controller = new AbortController();
    this.activeAbortController = controller;

    const eouStartMs = performance.now();
    this.conversation.addStudentTurn(crypto.randomUUID(), clean);
    this.emit({
      type: 'transcript',
      role: 'student',
      text: clean,
      isFinal: true,
      generationId: myGenId,
    });

    await this.streamTutorResponse(responseId, myGenId, eouStartMs, controller.signal);
  }

  private async processSpokenUtterance(chunks: Buffer[]): Promise<void> {
    if (!this.client) return;

    this.cancelInFlight();
    const myGenId = this.generationId;
    const responseId = `groq_${Date.now()}_${myGenId}`;
    this.activeResponseId = responseId;

    const controller = new AbortController();
    this.activeAbortController = controller;
    const eouStartMs = performance.now();

    try {
      const wavBuffer = encodePcm16ToWav(chunks, 16000, 1);
      const file = await toFile(wavBuffer, 'utterance.wav', { type: 'audio/wav' });
      const langHint = WHISPER_LANGUAGE_HINT[this.settings.language];

      const sttStartMs = performance.now();
      const { data: transcription, response: rawResponse } = await this.client.audio.transcriptions
        .create(
          {
            file,
            model: this.cfg.GROQ_STT_MODEL,
            ...(langHint ? { language: langHint } : {}),
            ...(this.settings.language === 'hinglish' || this.settings.language === 'auto'
              ? { prompt: 'Spoken student tutoring question in English, Hindi, Marathi, or Hinglish.' }
              : {}),
            response_format: 'json',
            temperature: 0,
          },
          { signal: controller.signal }
        )
        .withResponse();

      this.quota.updateFromHeaders('groq', rawResponse.headers);
      const sttLatencyMs = Math.round(performance.now() - sttStartMs);

      if (controller.signal.aborted || myGenId !== this.generationId) {
        return;
      }

      const studentText = (transcription.text ?? '').trim();
      if (!studentText) {
        this.activeResponseId = null;
        return;
      }

      this.emit({
        type: 'metrics',
        provider: 'groq',
        model: this.cfg.GROQ_STT_MODEL,
        sttLatencyMs,
      });

      this.conversation.addStudentTurn(crypto.randomUUID(), studentText);
      this.emit({
        type: 'transcript',
        role: 'student',
        text: studentText,
        isFinal: true,
        generationId: myGenId,
      });

      await this.streamTutorResponse(responseId, myGenId, eouStartMs, controller.signal);
    } catch (err) {
      if (controller.signal.aborted) return;
      this.handleGroqFailure(err);
    }
  }

  private async streamTutorResponse(
    responseId: string,
    myGenId: number,
    eouStartMs: number,
    signal: AbortSignal
  ): Promise<void> {
    if (!this.client) return;

    const systemInstruction = buildTutorSystemInstruction({
      language: this.settings.language,
      level: this.settings.level,
      subject: this.settings.subject,
      lastInterruptedPoint: this.conversation.getLastInterruptedPoint(),
    });

    type ChatMessage =
      | { role: 'system' | 'user' | 'assistant'; content: string }
      | {
          role: 'assistant';
          content: string | null;
          tool_calls: Array<{
            id: string;
            type: 'function';
            function: { name: string; arguments: string };
          }>;
        }
      | { role: 'tool'; tool_call_id: string; content: string };

    const messages: ChatMessage[] = [
      { role: 'system', content: systemInstruction },
      ...this.conversation.toChatMessages(),
    ];

    const chunker = new SentenceChunker();
    let fullResponse = '';
    let firstTokenRecorded = false;
    let firstTtsRecorded = false;

    const modelsToTry =
      this.cfg.GROQ_FALLBACK_MODEL && this.cfg.GROQ_FALLBACK_MODEL !== this.cfg.GROQ_LLM_MODEL
        ? [this.cfg.GROQ_LLM_MODEL, this.cfg.GROQ_FALLBACK_MODEL]
        : [this.cfg.GROQ_LLM_MODEL];

    for (let attempt = 0; attempt < modelsToTry.length; attempt++) {
      const modelId = modelsToTry[attempt];
      this.activeModel = modelId;

      try {
        // Allow up to 2 tool-calling rounds before final streamed explanation
        for (let round = 0; round < 3; round++) {
          if (signal.aborted || myGenId !== this.generationId) return;

          const llmStartMs = performance.now();
          const { data: stream, response: rawResponse } = await this.client.chat.completions
            .create(
              {
                model: modelId,
                messages: messages as never,
                tools: round < 2 ? (this.tools.getOpenAITools() as never) : undefined,
                tool_choice: round < 2 ? 'auto' : undefined,
                stream: true,
                temperature: 0.4,
                max_completion_tokens: 700,
              },
              { signal }
            )
            .withResponse();

          this.quota.updateFromHeaders('groq', rawResponse.headers);

          const pendingToolCalls = new Map<
            number,
            { id: string; name: string; arguments: string }
          >();

          for await (const part of stream) {
            if (signal.aborted || myGenId !== this.generationId) return;

            const choice = part.choices?.[0];
            if (!choice) continue;

            const delta = choice.delta;
            if (delta?.tool_calls?.length) {
              for (const tc of delta.tool_calls) {
                const idx = tc.index ?? 0;
                const existing = pendingToolCalls.get(idx) ?? {
                  id: tc.id ?? `call_${idx}`,
                  name: tc.function?.name ?? '',
                  arguments: '',
                };
                if (tc.id) existing.id = tc.id;
                if (tc.function?.name) existing.name = tc.function.name;
                if (tc.function?.arguments) existing.arguments += tc.function.arguments;
                pendingToolCalls.set(idx, existing);
              }
            }

            const token = delta?.content ?? '';
            if (token) {
              if (!firstTokenRecorded) {
                firstTokenRecorded = true;
                const ttftMs = Math.round(performance.now() - llmStartMs);
                this.emit({
                  type: 'metrics',
                  provider: 'groq',
                  model: modelId,
                  ttftMs,
                });
              }

              fullResponse += token;
              this.emit({
                type: 'transcript',
                role: 'tutor',
                text: fullResponse,
                delta: token,
                isFinal: false,
                responseId,
                generationId: myGenId,
              });

              const readyPhrases = chunker.push(token);
              for (const phrase of readyPhrases) {
                if (!firstTtsRecorded) {
                  firstTtsRecorded = true;
                  this.emit({
                    type: 'metrics',
                    provider: 'groq',
                    model: modelId,
                    eouToFirstAudioMs: Math.round(performance.now() - eouStartMs),
                  });
                }
                this.emit({
                  type: 'tts_chunk',
                  provider: 'groq',
                  responseId,
                  generationId: myGenId,
                  text: phrase,
                  language: this.detectLanguageHint(phrase),
                  isFinalChunk: false,
                });
              }
            }
          }

          if (pendingToolCalls.size > 0) {
            const toolCalls = Array.from(pendingToolCalls.values()).map((tc) => ({
              id: tc.id,
              type: 'function' as const,
              function: {
                name: tc.name,
                arguments: tc.arguments,
              },
            }));

            messages.push({
              role: 'assistant',
              content: fullResponse || null,
              tool_calls: toolCalls,
            });

            for (const tc of toolCalls) {
              if (signal.aborted || myGenId !== this.generationId) return;
              const execRes = await this.tools.execute(tc.function.name, tc.function.arguments);
              this.emit({
                type: 'tool_activity',
                toolName: execRes.toolName,
                inputSummary: execRes.inputSummary,
                outputSummary: execRes.outputSummary,
                grounded: execRes.grounded,
              });
              messages.push({
                role: 'tool',
                tool_call_id: tc.id,
                content: JSON.stringify(execRes.payload),
              });
            }

            // Reset partial preamble before final grounded answer stream if empty
            continue;
          }

          // No tool calls -> stream finished!
          break;
        }

        if (signal.aborted || myGenId !== this.generationId) return;

        const tail = chunker.flush();
        if (tail) {
          if (!firstTtsRecorded) {
            firstTtsRecorded = true;
            this.emit({
              type: 'metrics',
              provider: 'groq',
              model: modelId,
              eouToFirstAudioMs: Math.round(performance.now() - eouStartMs),
            });
          }
          this.emit({
            type: 'tts_chunk',
            provider: 'groq',
            responseId,
            generationId: myGenId,
            text: tail,
            language: this.detectLanguageHint(tail),
            isFinalChunk: true,
          });
        }

        if (fullResponse.trim()) {
          this.emit({
            type: 'transcript',
            role: 'tutor',
            text: fullResponse.trim(),
            isFinal: true,
            responseId,
            generationId: myGenId,
          });
        }

        this.quota.recordSuccess('groq');
        this.emit({
          type: 'turn_complete',
          provider: 'groq',
          responseId,
          generationId: myGenId,
          interrupted: false,
        });
        this.activeResponseId = null;
        return;
      } catch (err) {
        if (signal.aborted || myGenId !== this.generationId) return;
        const hasFallbackModel = attempt + 1 < modelsToTry.length;
        if (hasFallbackModel && !fullResponse) {
          continue;
        }
        this.handleGroqFailure(err);
        return;
      }
    }
  }

  private detectLanguageHint(text: string): LanguagePreference {
    if (this.settings.language !== 'auto') {
      return this.settings.language;
    }
    // Check Devanagari script range (Hindi / Marathi)
    if (/[\u0900-\u097F]/.test(text)) {
      if (/\b(आहे|नाही|तुम्ही|काय|कसे|म्हणजे|असते)\b/.test(text)) {
        return 'mr';
      }
      return 'hi';
    }
    return 'en';
  }

  private handleGroqFailure(err: unknown): void {
    const classified = this.quota.recordError('groq', err);
    this.lastError = classified.message;
    this.activeResponseId = null;
    this.setState('error');
    this.emit({
      type: 'provider_error',
      provider: 'groq',
      classified,
      recoverable: classified.retryable,
    });
  }

  private cancelInFlight(): void {
    this.generationId += 1;
    if (this.activeAbortController) {
      this.activeAbortController.abort();
      this.activeAbortController = null;
    }
    this.activeResponseId = null;
  }

  public async interrupt(responseId: string): Promise<void> {
    this.clearAudioBuffer();
    const interruptedId = this.activeResponseId ?? responseId;
    this.cancelInFlight();
    if (interruptedId) {
      this.emit({
        type: 'turn_complete',
        provider: 'groq',
        responseId: interruptedId,
        generationId: this.generationId,
        interrupted: true,
      });
    }
  }

  public async updateContext(settings: SessionSettings): Promise<void> {
    this.settings = { ...settings };
    this.conversation.updateMetadata({
      language: settings.language,
      level: settings.level,
      subject: settings.subject,
    });
  }

  public async disconnect(): Promise<void> {
    this.cancelInFlight();
    this.clearAudioBuffer();
    this.client = null;
    this.setState('disconnected');
  }
}
