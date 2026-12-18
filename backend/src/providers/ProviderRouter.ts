import type { AppConfig } from '../config/env.js';
import type { ConversationService } from '../services/ConversationService.js';
import type { ProviderId, QuotaManager } from '../services/QuotaManager.js';
import type { TutorToolExecutor } from '../tools/toolExecutor.js';
import { GeminiLiveProvider } from './GeminiLiveProvider.js';
import { GroqProvider } from './GroqProvider.js';
import { OllamaProvider } from './OllamaProvider.js';
import type {
  ProviderMode,
  ProviderStatus,
  SessionSettings,
  TutorEvent,
  TutorEventListener,
  TutorProvider,
} from './types.js';

export type RouterEvent =
  | TutorEvent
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
    };

export type RouterEventListener = (event: RouterEvent) => void;

export class ProviderRouter {
  private gemini: GeminiLiveProvider;
  private groq: GroqProvider;
  private ollama: OllamaProvider;
  private activeProviderId: ProviderId | null = null;
  private listeners = new Set<RouterEventListener>();
  private unsubscribers: Array<() => void> = [];
  private settings: SessionSettings;
  private switching = false;
  private disposed = false;

  constructor(
    private readonly cfg: AppConfig,
    private readonly conversation: ConversationService,
    private readonly quota: QuotaManager,
    private readonly tools: TutorToolExecutor,
    initialSettings: SessionSettings
  ) {
    this.settings = { ...initialSettings };
    this.gemini = new GeminiLiveProvider(cfg, conversation, quota, tools, this.settings);
    this.groq = new GroqProvider(cfg, conversation, quota, tools, this.settings);
    this.ollama = new OllamaProvider(cfg, conversation, quota, tools, this.settings);

    this.unsubscribers.push(
      this.gemini.onEvent((ev) => this.handleProviderEvent('gemini', ev)),
      this.groq.onEvent((ev) => this.handleProviderEvent('groq', ev)),
      this.ollama.onEvent((ev) => this.handleProviderEvent('ollama', ev))
    );
  }

  public onEvent(listener: RouterEventListener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private emit(event: RouterEvent): void {
    for (const listener of this.listeners) {
      listener(event);
    }
  }

  public getActiveProviderId(): ProviderId | null {
    return this.activeProviderId;
  }

  public getActiveProvider(): TutorProvider | null {
    if (this.activeProviderId === 'gemini') return this.gemini;
    if (this.activeProviderId === 'groq') return this.groq;
    if (this.activeProviderId === 'ollama') return this.ollama;
    return null;
  }

  private getProvider(providerId: ProviderId): TutorProvider {
    if (providerId === 'gemini') return this.gemini;
    if (providerId === 'groq') return this.groq;
    return this.ollama;
  }

  public getStatus(): ProviderStatus | null {
    return this.getActiveProvider()?.getStatus() ?? null;
  }

  private getOrderedCandidates(mode: ProviderMode = this.settings.providerMode): ProviderId[] {
    if (mode === 'gemini-only') return ['gemini'];
    if (mode === 'groq-only') return ['groq'];
    if (mode === 'ollama-only') return ['ollama'];

    const primary = this.cfg.PRIMARY_PROVIDER;
    const fallback = this.cfg.FALLBACK_PROVIDER;
    const list: ProviderId[] = [primary];
    if (this.cfg.ENABLE_AUTO_FALLBACK && fallback !== primary) {
      list.push(fallback);
    }
    return list;
  }

  public async connect(): Promise<ProviderId> {
    const candidates = this.getOrderedCandidates();
    let lastErrMsg = '';

    for (const candidate of candidates) {
      if (!this.quota.isUsable(candidate)) {
        continue;
      }

      try {
        const provider = this.getProvider(candidate);
        await provider.connect();
        this.activeProviderId = candidate;
        return candidate;
      } catch (err) {
        lastErrMsg = err instanceof Error ? err.message : String(err);
      }
    }

    const snap = this.quota.getSnapshot();
    const message = this.buildExhaustedMessage(
      snap.gemini.lastError,
      snap.groq.lastError,
      lastErrMsg,
      snap.ollama.lastError
    );
    this.emit({
      type: 'all_providers_exhausted',
      message,
      geminiError: snap.gemini.lastError,
      groqError: snap.groq.lastError,
    });
    throw new Error(message);
  }

  private buildExhaustedMessage(
    geminiErr: string | null,
    groqErr: string | null,
    fallbackMsg: string,
    ollamaErr: string | null = null
  ): string {
    const parts: string[] = [];
    if (this.settings.providerMode !== 'gemini-only' && this.settings.providerMode !== 'groq-only' && ollamaErr) {
      parts.push(`Ollama: ${ollamaErr}`);
    }
    if (this.settings.providerMode !== 'groq-only' && geminiErr) {
      parts.push(`Gemini: ${geminiErr}`);
    }
    if (this.settings.providerMode !== 'gemini-only' && groqErr) {
      parts.push(`Groq: ${groqErr}`);
    }
    if (parts.length === 0 && fallbackMsg) {
      parts.push(fallbackMsg);
    }
    return `No free-tier AI provider is currently available (${parts.join(' | ')}). Paid APIs are disabled.`;
  }

  private handleProviderEvent(source: ProviderId, event: TutorEvent): void {
    if (this.disposed) return;

    // Filter out stale events from inactive provider unless it's an error while switching
    if (this.activeProviderId !== null && source !== this.activeProviderId) {
      return;
    }

    if (event.type === 'provider_error') {
      this.emit(event);
      if (
        !this.switching &&
        this.settings.providerMode === 'auto' &&
        this.cfg.ENABLE_AUTO_FALLBACK &&
        event.classified.shouldFallback
      ) {
        const nextCandidate = this.getOrderedCandidates().find(
          (id) => id !== source && this.quota.isUsable(id)
        );
        if (nextCandidate) {
          void this.switchProvider(source, nextCandidate, event.classified.message);
        } else {
          const snap = this.quota.getSnapshot();
          this.emit({
            type: 'all_providers_exhausted',
            message: this.buildExhaustedMessage(
              snap.gemini.lastError,
              snap.groq.lastError,
              event.classified.message,
              snap.ollama.lastError
            ),
            geminiError: snap.gemini.lastError,
            groqError: snap.groq.lastError,
          });
        }
      }
      return;
    }

    this.emit(event);
  }

  public async switchProvider(from: ProviderId, to: ProviderId, reason: string): Promise<void> {
    if (this.switching || this.disposed) return;
    this.switching = true;

    try {
      const oldProvider = this.getProvider(from);
      const oldStatus = oldProvider.getStatus();

      // 1. Stop active audio & invalidate pending responses
      await oldProvider.interrupt(oldStatus.activeResponseId ?? '');
      // 2. Disconnect failing/previous provider cleanly
      await oldProvider.disconnect();

      // 3. Connect target provider (ConversationService already preserves verified played transcript)
      const nextProvider = this.getProvider(to);
      await nextProvider.updateContext(this.settings);
      await nextProvider.connect();
      this.activeProviderId = to;

      this.emit({
        type: 'provider_switched',
        from,
        to,
        model: nextProvider.getStatus().model,
        reason,
      });
    } catch (err) {
      const snap = this.quota.getSnapshot();
      const msg = err instanceof Error ? err.message : String(err);
      this.emit({
        type: 'all_providers_exhausted',
        message: this.buildExhaustedMessage(snap.gemini.lastError, snap.groq.lastError, msg, snap.ollama.lastError),
        geminiError: snap.gemini.lastError,
        groqError: snap.groq.lastError,
      });
    } finally {
      this.switching = false;
    }
  }

  public async updateSettings(next: SessionSettings): Promise<void> {
    const prevMode = this.settings.providerMode;
    this.settings = { ...next };

    await Promise.all([
      this.gemini.updateContext(next),
      this.groq.updateContext(next),
      this.ollama.updateContext(next),
    ]);

    if (!this.activeProviderId) return;

    if (next.providerMode !== prevMode) {
      if (next.providerMode === 'groq-only' && this.activeProviderId !== 'groq') {
        await this.switchProvider(this.activeProviderId, 'groq', 'User selected Groq-only mode');
      } else if (next.providerMode === 'gemini-only' && this.activeProviderId !== 'gemini') {
        await this.switchProvider(this.activeProviderId, 'gemini', 'User selected Gemini-only mode');
      } else if (next.providerMode === 'ollama-only' && this.activeProviderId !== 'ollama') {
        await this.switchProvider(this.activeProviderId, 'ollama', 'User selected Ollama-only mode');
      }
    }
  }

  public sendAudio(audio: ArrayBuffer): void {
    this.getActiveProvider()?.sendAudio(audio);
  }

  public sendAudioStreamEnd(): void {
    this.getActiveProvider()?.sendAudioStreamEnd();
  }

  public async sendTextTurn(text: string): Promise<void> {
    let provider = this.getActiveProvider();
    if (!provider) {
      await this.connect();
      provider = this.getActiveProvider();
    }
    if (!provider) {
      throw new Error('No provider connected.');
    }
    await provider.sendTextTurn(text);
  }

  public async interrupt(responseId: string): Promise<void> {
    await this.getActiveProvider()?.interrupt(responseId);
  }

  public async disconnect(): Promise<void> {
    this.disposed = true;
    for (const unsub of this.unsubscribers) unsub();
    this.unsubscribers = [];
    await Promise.all([this.gemini.disconnect(), this.groq.disconnect(), this.ollama.disconnect()]);
    this.activeProviderId = null;
  }
}
