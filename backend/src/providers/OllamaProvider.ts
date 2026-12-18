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
import type {
  ProviderConnectionState,
  ProviderStatus,
  SessionSettings,
  TutorEvent,
  TutorEventListener,
  TutorProvider,
} from './types.js';

interface OllamaModel {
  name?: string;
  model?: string;
}

interface OllamaTagsResponse {
  models?: OllamaModel[];
}

interface OllamaChatChunk {
  message?: { content?: string; tool_calls?: OllamaToolCall[] };
  error?: string;
}

interface OllamaToolCall {
  index?: number;
  function: {
    name: string;
    arguments: Record<string, unknown> | string;
  };
}

export class OllamaProvider implements TutorProvider {
  private state: ProviderConnectionState = 'disconnected';
  private lastError: string | null = null;
  private listeners = new Set<TutorEventListener>();
  private activeResponseId: string | null = null;
  private generationId = 0;
  private activeAbortController: AbortController | null = null;
  private connectionPromise: Promise<void> | null = null;
  private settings: SessionSettings;
  private audioUnsupportedNotified = false;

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
    return () => this.listeners.delete(listener);
  }

  private emit(event: TutorEvent): void {
    for (const listener of this.listeners) listener(event);
  }

  private setState(state: ProviderConnectionState): void {
    this.state = state;
    this.emit({ type: 'state', provider: 'ollama', state });
  }

  public getStatus(): ProviderStatus {
    return {
      provider: 'ollama',
      model: this.cfg.OLLAMA_MODEL,
      state: this.state,
      connected: this.state === 'ready',
      lastError: this.lastError,
      activeResponseId: this.activeResponseId,
      generationId: this.generationId,
    };
  }

  public async connect(): Promise<void> {
    if (this.state === 'ready') return;
    if (this.connectionPromise) return this.connectionPromise;

    this.connectionPromise = this.connectAndCheckAvailability();
    try {
      await this.connectionPromise;
    } finally {
      this.connectionPromise = null;
    }
  }

  private async connectAndCheckAvailability(): Promise<void> {
    this.setState('connecting');
    this.lastError = null;

    try {
      const response = await fetch(`${this.getBaseUrl()}/api/tags`);
      if (!response.ok) {
        throw new Error(`Ollama availability check failed with HTTP ${response.status}.`);
      }

      const result = (await response.json()) as OllamaTagsResponse;
      const modelIsInstalled = (result.models ?? []).some((model) =>
        [model.name, model.model].some(
          (name) => name?.toLowerCase() === this.cfg.OLLAMA_MODEL.toLowerCase()
        )
      );
      if (!modelIsInstalled) {
        throw Object.assign(
          new Error(`Ollama model "${this.cfg.OLLAMA_MODEL}" is not installed.`),
          { status: 404 }
        );
      }

      this.quota.recordSuccess('ollama');
      this.setState('ready');
      this.emit({
        type: 'ready',
        provider: 'ollama',
        model: this.cfg.OLLAMA_MODEL,
      });
    } catch (err) {
      this.recordFailure(err);
      throw err;
    }
  }

  private getBaseUrl(): string {
    return this.cfg.OLLAMA_BASE_URL.replace(/\/+$/, '');
  }

  public sendAudio(_audio: ArrayBuffer): void {
    if (this.audioUnsupportedNotified) return;
    this.audioUnsupportedNotified = true;
    this.emit({
      type: 'provider_error',
      provider: 'ollama',
      classified: {
        category: 'unknown',
        retryable: false,
        shouldFallback: false,
        retryAfterMs: null,
        message: 'OllamaProvider accepts text only. Transcribe microphone audio locally in the browser before sending a text turn.',
      },
      recoverable: false,
    });
  }

  public sendAudioStreamEnd(): void {}

  public async sendTextTurn(text: string): Promise<void> {
    const clean = text.trim();
    if (!clean) return;

    this.cancelInFlight();
    if (this.state !== 'ready') await this.connect();

    const myGenerationId = this.generationId;
    const responseId = `ollama_${crypto.randomUUID()}`;
    const controller = new AbortController();
    this.activeAbortController = controller;
    this.activeResponseId = responseId;
    const eouStartMs = performance.now();

    this.conversation.addStudentTurn(crypto.randomUUID(), clean);
    this.emit({
      type: 'transcript',
      role: 'student',
      text: clean,
      isFinal: true,
      generationId: myGenerationId,
    });

    await this.streamTutorResponse(
      responseId,
      myGenerationId,
      eouStartMs,
      controller
    );
  }

  private async streamTutorResponse(
    responseId: string,
    myGenerationId: number,
    eouStartMs: number,
    controller: AbortController
  ): Promise<void> {
    const { signal } = controller;
    const llmStartMs = performance.now();
    const systemInstruction = [
      buildTutorSystemInstruction({
        language: this.settings.language,
        level: this.settings.level,
        subject: this.settings.subject,
        lastInterruptedPoint: this.conversation.getLastInterruptedPoint(),
      }),
      'Use the calculator tool for arithmetic, unit conversions, derivatives, and symbolic calculations. Use the local curriculum retrieval tool when answering curriculum-specific factual questions. Wait for tool results before stating verified values or curriculum facts. If a tool reports an error or no grounded match, say so clearly.',
    ].join('\n\n');
    const messages: Array<Record<string, unknown>> = [
      { role: 'system', content: systemInstruction },
      ...this.conversation.toChatMessages(),
    ];
    const chunker = new SentenceChunker();
    let fullResponse = '';
    let firstTokenRecorded = false;
    let firstTtsRecorded = false;

    try {
      let toolRound = 0;
      while (true) {
        const response = await fetch(`${this.getBaseUrl()}/api/chat`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            model: this.cfg.OLLAMA_MODEL,
            messages,
            tools: this.tools.getOpenAITools(),
            stream: true,
          }),
          signal,
        });

        if (!response.ok) {
          const detail = await response.text();
          throw new Error(
            `Ollama chat request failed with HTTP ${response.status}${detail ? `: ${detail}` : ''}.`
          );
        }
        if (!response.body) {
          throw new Error('Ollama chat response did not contain a stream.');
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        const toolCalls = new Map<number, OllamaToolCall>();
        let pending = '';

        const processLine = (line: string) => {
          if (signal.aborted || myGenerationId !== this.generationId || !line.trim()) return;

          let chunk: OllamaChatChunk;
          try {
            chunk = JSON.parse(line) as OllamaChatChunk;
          } catch {
            throw new Error('Ollama returned an invalid streaming response.');
          }
          if (chunk.error) throw new Error(`Ollama chat error: ${chunk.error}`);

          for (const call of chunk.message?.tool_calls ?? []) {
            const index = call.index ?? toolCalls.size;
            toolCalls.set(index, call);
          }

          const token = chunk.message?.content ?? '';
          if (!token) return;

          if (!firstTokenRecorded) {
            firstTokenRecorded = true;
            this.emit({
              type: 'metrics',
              provider: 'ollama',
              model: this.cfg.OLLAMA_MODEL,
              ttftMs: Math.round(performance.now() - llmStartMs),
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
            generationId: myGenerationId,
          });

          for (const phrase of chunker.push(token)) {
            if (!firstTtsRecorded) {
              firstTtsRecorded = true;
              this.emit({
                type: 'metrics',
                provider: 'ollama',
                model: this.cfg.OLLAMA_MODEL,
                eouToFirstAudioMs: Math.round(performance.now() - eouStartMs),
              });
            }
            this.emit({
              type: 'tts_chunk',
              provider: 'ollama',
              responseId,
              generationId: myGenerationId,
              text: phrase,
              language: this.detectLanguageHint(phrase),
              isFinalChunk: false,
            });
          }
        };

        try {
          while (true) {
            const { value, done } = await reader.read();
            if (signal.aborted || myGenerationId !== this.generationId) return;
            pending += decoder.decode(value, { stream: !done });

            let newlineIndex = pending.indexOf('\n');
            while (newlineIndex !== -1) {
              processLine(pending.slice(0, newlineIndex));
              pending = pending.slice(newlineIndex + 1);
              newlineIndex = pending.indexOf('\n');
            }

            if (done) {
              if (pending.trim()) processLine(pending);
              break;
            }
          }
        } finally {
          reader.releaseLock();
        }

        if (signal.aborted || myGenerationId !== this.generationId) return;
        const calls = [...toolCalls.values()];
        if (calls.length === 0) break;
        if (toolRound >= 3) {
          throw new Error('Ollama exceeded the local tool-call limit for one turn.');
        }

        messages.push({ role: 'assistant', content: '', tool_calls: calls });
        for (const call of calls) {
          const result = await this.tools.execute(call.function.name, call.function.arguments);
          this.emit({
            type: 'tool_activity',
            toolName: result.toolName,
            inputSummary: result.inputSummary,
            outputSummary: result.outputSummary,
            grounded: result.grounded,
          });
          messages.push({
            role: 'tool',
            tool_name: call.function.name,
            content: JSON.stringify(result.payload),
          });
        }
        toolRound += 1;
      }

      if (signal.aborted || myGenerationId !== this.generationId) return;
      if (!fullResponse.trim()) {
        throw new Error('Ollama returned an empty response.');
      }

      const tail = chunker.flush();
      if (tail) {
        if (!firstTtsRecorded) {
          this.emit({
            type: 'metrics',
            provider: 'ollama',
            model: this.cfg.OLLAMA_MODEL,
            eouToFirstAudioMs: Math.round(performance.now() - eouStartMs),
          });
        }
        this.emit({
          type: 'tts_chunk',
          provider: 'ollama',
          responseId,
          generationId: myGenerationId,
          text: tail,
          language: this.detectLanguageHint(tail),
          isFinalChunk: true,
        });
      }

      this.emit({
        type: 'transcript',
        role: 'tutor',
        text: fullResponse.trim(),
        isFinal: true,
        responseId,
        generationId: myGenerationId,
      });
      this.quota.recordSuccess('ollama');
      this.emit({
        type: 'turn_complete',
        provider: 'ollama',
        responseId,
        generationId: myGenerationId,
        interrupted: false,
      });
      this.activeResponseId = null;
    } catch (err) {
      if (signal.aborted || myGenerationId !== this.generationId) return;
      this.recordFailure(err);
    } finally {
      if (this.activeAbortController === controller) {
        this.activeAbortController = null;
      }
    }
  }

  private detectLanguageHint(text: string): LanguagePreference {
    if (this.settings.language !== 'auto') return this.settings.language;
    if (/[\u0900-\u097F]/.test(text)) {
      return /\b(आहे|नाही|तुम्ही|काय|कसे|म्हणजे|असते)\b/.test(text) ? 'mr' : 'hi';
    }
    return 'en';
  }

  private recordFailure(err: unknown): void {
    const classified = this.quota.recordError('ollama', err);
    this.lastError = classified.message;
    this.activeResponseId = null;
    this.setState('error');
    this.emit({
      type: 'provider_error',
      provider: 'ollama',
      classified,
      recoverable: classified.retryable,
    });
  }

  private cancelInFlight(): void {
    this.generationId += 1;
    this.activeAbortController?.abort();
    this.activeAbortController = null;
    this.activeResponseId = null;
  }

  public async interrupt(responseId: string): Promise<void> {
    const interruptedId = this.activeResponseId ?? responseId;
    this.cancelInFlight();
    if (interruptedId) {
      this.emit({
        type: 'turn_complete',
        provider: 'ollama',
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
    this.setState('disconnected');
  }
}
