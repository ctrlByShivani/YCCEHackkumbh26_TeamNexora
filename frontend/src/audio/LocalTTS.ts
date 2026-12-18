import type { AudioPlaybackManager } from './AudioPlayback';
import type { LanguagePreference } from '../types/tutor';

export interface TtsSpeakRequest {
  text: string;
  language: LanguagePreference;
  responseId: string;
  generationId: number;
  speed?: number;
}

export interface TtsStatusInfo {
  engine: string;
  kokoroStatus: 'idle' | 'loading' | 'ready' | 'unavailable';
  notice: string | null;
}

interface PendingJob {
  resolve: (played: boolean) => void;
  generationId: number;
  engine: 'kokoro' | 'browser';
  audioScheduled: boolean;
}

interface ResponseSpeechState {
  responseId: string;
  generationId: number;
  pendingChunks: number;
  generationComplete: boolean;
}

export interface TtsChunkPlaybackCompleteEvent {
  responseId: string;
  generationId: number;
  text: string;
}

export interface TtsResponsePlaybackCompleteEvent {
  responseId: string;
  generationId: number;
}

export class LocalTTSManager {
  private kokoroWorker: Worker | null = null;
  private kokoroStatus: 'idle' | 'loading' | 'ready' | 'unavailable' = 'idle';
  private generationFloor = 0;
  private cancellationEpoch = 0;
  private pendingJobs = new Map<string, PendingJob>();
  private responseStates = new Map<string, ResponseSpeechState>();
  private cancelledResponseIds = new Set<string>();
  private queue: Promise<void> = Promise.resolve();
  private lastNotice: string | null = null;
  private lastEngine = 'Local / Browser TTS';
  private activeCount = 0;

  private statusListeners = new Set<(info: TtsStatusInfo) => void>();
  private speakingListeners = new Set<(speaking: boolean) => void>();
  private chunkPlaybackListeners = new Set<(event: TtsChunkPlaybackCompleteEvent) => void>();
  private responsePlaybackListeners = new Set<(event: TtsResponsePlaybackCompleteEvent) => void>();

  constructor(private readonly playback: AudioPlaybackManager) {}

  public onStatusChange(listener: (info: TtsStatusInfo) => void): () => void {
    this.statusListeners.add(listener);
    return () => this.statusListeners.delete(listener);
  }

  public onSpeakingChange(listener: (speaking: boolean) => void): () => void {
    this.speakingListeners.add(listener);
    return () => this.speakingListeners.delete(listener);
  }

  public onChunkPlaybackComplete(
    listener: (event: TtsChunkPlaybackCompleteEvent) => void
  ): () => void {
    this.chunkPlaybackListeners.add(listener);
    return () => this.chunkPlaybackListeners.delete(listener);
  }

  public onResponsePlaybackComplete(
    listener: (event: TtsResponsePlaybackCompleteEvent) => void
  ): () => void {
    this.responsePlaybackListeners.add(listener);
    return () => this.responsePlaybackListeners.delete(listener);
  }

  public isSpeaking(): boolean {
    return (
      this.activeCount > 0 ||
      (typeof window !== 'undefined' &&
        'speechSynthesis' in window &&
        Boolean(window.speechSynthesis.speaking))
    );
  }

  private setActiveDelta(delta: number): void {
    const wasSpeaking = this.activeCount > 0;
    this.activeCount = Math.max(0, this.activeCount + delta);
    const nowSpeaking = this.activeCount > 0;
    if (wasSpeaking !== nowSpeaking) {
      for (const l of this.speakingListeners) l(nowSpeaking);
    }
  }

  private emitStatus(): void {
    const info = this.getStatus();
    for (const l of this.statusListeners) l(info);
  }

  public getStatus(): TtsStatusInfo {
    return {
      engine: this.lastEngine,
      kokoroStatus: this.kokoroStatus,
      notice: this.lastNotice,
    };
  }

  public preloadKokoro(): void {
    if (this.kokoroStatus === 'ready' || this.kokoroStatus === 'loading' || this.kokoroStatus === 'unavailable') {
      return;
    }
    try {
      this.ensureKokoroWorker();
      this.kokoroWorker?.postMessage({ type: 'preload' });
    } catch (err) {
      this.markKokoroUnavailable(err);
    }
  }

  private markKokoroUnavailable(err: unknown): void {
    this.kokoroStatus = 'unavailable';
    const message = err instanceof Error ? err.message : String(err);
    this.lastNotice = `Kokoro 82M local TTS unavailable (${message}); using browser speechSynthesis.`;
    this.emitStatus();
  }

  private ensureKokoroWorker(): void {
    if (this.kokoroWorker) return;
    const worker = new Worker(new URL('../workers/kokoro.worker.ts', import.meta.url), {
      type: 'module',
    });

    worker.onmessage = (event: MessageEvent) => {
      const msg = event.data;
      if (!msg || typeof msg !== 'object') return;

      if (msg.type === 'status') {
        if (msg.status === 'loading') this.kokoroStatus = 'loading';
        else if (msg.status === 'ready') this.kokoroStatus = 'ready';
        else if (msg.status === 'error') {
          this.markKokoroUnavailable(msg.message ?? 'Kokoro worker failed.');
          return;
        }
        this.emitStatus();
        return;
      }

      if (msg.type === 'audio') {
        const jobId = String(msg.jobId);
        const job = this.pendingJobs.get(jobId);
        if (!job) return;

        if (
          msg.generationId >= this.generationFloor &&
          !this.playback.isResponseCancelled(msg.responseId, msg.generationId)
        ) {
          try {
            job.audioScheduled = true;
            const accepted = this.playback.enqueueFloat32({
              samples: msg.samples as Float32Array,
              sampleRate: Number(msg.sampleRate ?? 24000),
              responseId: String(msg.responseId),
              generationId: Number(msg.generationId),
            }, {
              onPlaybackComplete: () => this.resolvePendingJob(jobId, true),
            });
            if (!accepted) this.resolvePendingJob(jobId, false);
          } catch (err) {
            this.lastNotice = `Kokoro audio playback failed (${err instanceof Error ? err.message : String(err)}).`;
            this.emitStatus();
            this.resolvePendingJob(jobId, false);
          }
        } else {
          this.resolvePendingJob(jobId, false);
        }
        return;
      }

      if (msg.type === 'synth_error') {
        this.resolvePendingJob(String(msg.jobId), false);
      }
    };

    worker.onerror = () => {
      this.markKokoroUnavailable('Kokoro worker failed.');
      for (const [jobId, job] of this.pendingJobs) {
        if (job.engine === 'kokoro' && !job.audioScheduled) {
          this.resolvePendingJob(jobId, false);
        }
      }
    };

    this.kokoroWorker = worker;
  }

  /**
   * Queues a phrase chunk cleanly in arrival order while checking cancellation generationId.
   */
  public speakChunk(req: TtsSpeakRequest): void {
    if (req.generationId < this.generationFloor) return;
    const cleanText = this.sanitizeForSpeech(req.text);
    if (!cleanText) return;
    const responseState = this.getOrCreateResponseState(req.responseId, req.generationId);
    if (!responseState) return;

    const cancellationEpoch = this.cancellationEpoch;
    responseState.pendingChunks += 1;
    this.setActiveDelta(1);
    this.queue = this.queue.then(async () => {
      let played = false;
      try {
        if (!this.canPlay(req)) return;

        const detectedLang = this.resolveLanguageForText(cleanText, req.language);

        if (detectedLang === 'en' && this.kokoroStatus !== 'unavailable') {
          if (this.kokoroStatus === 'idle') {
            this.preloadKokoro();
          }
          if (this.kokoroStatus === 'ready') {
            this.lastEngine = 'Kokoro 82M ONNX (Local CPU WASM)';
            this.lastNotice = null;
            this.emitStatus();
            played = await this.speakWithKokoro({ ...req, text: cleanText });
          }
        }

        if (!played && this.canPlay(req)) {
          played = await this.speakWithBrowserSpeech(cleanText, detectedLang, req);
        }

        if (played && this.canPlay(req)) {
          for (const listener of this.chunkPlaybackListeners) {
            listener({
              responseId: req.responseId,
              generationId: req.generationId,
              text: cleanText,
            });
          }
        }
      } catch (err) {
        this.lastNotice = `Speech playback failed (${err instanceof Error ? err.message : String(err)}).`;
        this.emitStatus();
      } finally {
        this.completeResponseChunk(responseState);
        if (cancellationEpoch === this.cancellationEpoch) this.setActiveDelta(-1);
      }
    });
  }

  private getResponseKey(responseId: string, generationId: number): string {
    return `${responseId}\u0000${generationId}`;
  }

  private getOrCreateResponseState(
    responseId: string,
    generationId: number
  ): ResponseSpeechState | null {
    if (
      generationId < this.generationFloor ||
      this.cancelledResponseIds.has(responseId) ||
      this.playback.isResponseCancelled(responseId, generationId)
    ) {
      return null;
    }
    const key = this.getResponseKey(responseId, generationId);
    const existing = this.responseStates.get(key);
    if (existing) return existing;
    const state: ResponseSpeechState = {
      responseId,
      generationId,
      pendingChunks: 0,
      generationComplete: false,
    };
    this.responseStates.set(key, state);
    return state;
  }

  private completeResponseChunk(state: ResponseSpeechState): void {
    const key = this.getResponseKey(state.responseId, state.generationId);
    if (this.responseStates.get(key) !== state) return;
    state.pendingChunks = Math.max(0, state.pendingChunks - 1);
    this.notifyResponseCompleteIfReady(state);
  }

  public markResponseGenerationComplete(responseId: string, generationId: number): void {
    const state = this.getOrCreateResponseState(responseId, generationId);
    if (!state) return;
    state.generationComplete = true;
    this.notifyResponseCompleteIfReady(state);
  }

  private notifyResponseCompleteIfReady(state: ResponseSpeechState): void {
    if (!state.generationComplete || state.pendingChunks > 0) return;
    this.responseStates.delete(this.getResponseKey(state.responseId, state.generationId));
    const event = { responseId: state.responseId, generationId: state.generationId };
    for (const listener of this.responsePlaybackListeners) listener(event);
  }

  private canPlay(req: TtsSpeakRequest): boolean {
    return (
      req.generationId >= this.generationFloor &&
      !this.cancelledResponseIds.has(req.responseId) &&
      !this.playback.isResponseCancelled(req.responseId, req.generationId)
    );
  }

  private sanitizeForSpeech(text: string): string {
    return text
      .replace(/```[\s\S]*?```/g, ' ')
      .replace(/\\boxed\{([^}]*)\}/g, '$1')
      .replace(/\\\[|\\\]|\$\$|\$/g, ' ')
      .replace(/[*_`~#]/g, '')
      .replace(/\s+/g, ' ')
      .trim();
  }

  private resolveLanguageForText(text: string, pref: LanguagePreference): LanguagePreference {
    const hasDevanagari = /[\u0900-\u097F]/.test(text);
    if (pref === 'mr') return 'mr';
    if (pref === 'hi') return 'hi';
    if (hasDevanagari) {
      if (/\b(आहे|नाही|तुम्ही|काय|कसे|म्हणजे|असते)\b/.test(text)) {
        return 'mr';
      }
      return 'hi';
    }
    if (pref === 'hinglish') return 'hinglish';
    return 'en';
  }

  private speakWithKokoro(req: TtsSpeakRequest): Promise<boolean> {
    try {
      this.ensureKokoroWorker();
    } catch (err) {
      this.markKokoroUnavailable(err);
      return Promise.resolve(false);
    }
    if (!this.kokoroWorker) return Promise.resolve(false);

    const jobId = `kok_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    return new Promise<boolean>((resolve) => {
      this.pendingJobs.set(jobId, {
        resolve: (played) => resolve(played && this.canPlay(req)),
        generationId: req.generationId,
        engine: 'kokoro',
        audioScheduled: false,
      });
      try {
        this.kokoroWorker?.postMessage({
          type: 'synthesize',
          jobId,
          text: req.text,
          responseId: req.responseId,
          generationId: req.generationId,
          voice: 'af_heart',
          speed: req.speed ?? 1.0,
        });
      } catch (err) {
        this.markKokoroUnavailable(err);
        this.resolvePendingJob(jobId, false);
      }
    });
  }

  private selectVoiceForLanguage(lang: LanguagePreference): {
    voice: SpeechSynthesisVoice | null;
    langTag: string;
    missingReason: string | null;
  } {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      return {
        voice: null,
        langTag: 'en-US',
        missingReason: 'Browser speechSynthesis API is unavailable; showing text response.',
      };
    }

    const voices = window.speechSynthesis.getVoices();
    const byPrefix = (prefix: string) =>
      voices.find((v) => v.lang.toLowerCase().startsWith(prefix.toLowerCase())) ?? null;

    if (lang === 'mr') {
      const mrVoice = byPrefix('mr-in') ?? byPrefix('mr');
      if (!mrVoice) {
        return {
          voice: null,
          langTag: 'mr-IN',
          missingReason:
            'No Marathi (mr-IN) voice is installed on this browser/OS. Displaying Marathi text response instead of speaking with an incorrect language voice.',
        };
      }
      return { voice: mrVoice, langTag: mrVoice.lang, missingReason: null };
    }

    if (lang === 'hi') {
      const hiVoice = byPrefix('hi-in') ?? byPrefix('hi');
      if (!hiVoice) {
        return {
          voice: null,
          langTag: 'hi-IN',
          missingReason:
            'No Hindi (hi-IN) voice is installed on this browser/OS. Displaying Hindi text response instead of speaking with an incorrect language voice.',
        };
      }
      return { voice: hiVoice, langTag: hiVoice.lang, missingReason: null };
    }

    if (lang === 'hinglish') {
      const enIn = byPrefix('en-in') ?? byPrefix('hi-in') ?? byPrefix('en');
      return {
        voice: enIn,
        langTag: enIn?.lang ?? 'en-IN',
        missingReason: null,
      };
    }

    const enVoice = byPrefix('en-us') ?? byPrefix('en-gb') ?? byPrefix('en');
    return {
      voice: enVoice,
      langTag: enVoice?.lang ?? 'en-US',
      missingReason: null,
    };
  }

  private speakWithBrowserSpeech(
    text: string,
    lang: LanguagePreference,
    req: TtsSpeakRequest
  ): Promise<boolean> {
    const selection = this.selectVoiceForLanguage(lang);

    if (selection.missingReason) {
      this.lastEngine = 'Text-only (Voice missing)';
      this.lastNotice = selection.missingReason;
      this.emitStatus();
      return Promise.resolve(false);
    }

    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      return Promise.resolve(false);
    }

    this.lastEngine = `Browser SpeechSynthesis (${selection.voice?.name ?? selection.langTag})`;
    this.lastNotice = null;
    this.emitStatus();

    const jobId = `speech_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    return new Promise<boolean>((resolve) => {
      if (!this.canPlay(req)) {
        resolve(false);
        return;
      }

      this.pendingJobs.set(jobId, {
        resolve: (played) => resolve(played && this.canPlay(req)),
        generationId: req.generationId,
        engine: 'browser',
        audioScheduled: false,
      });
      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = selection.langTag;
      if (selection.voice) utter.voice = selection.voice;
      utter.rate = req.speed ?? 1.0;

      utter.onend = () => this.resolvePendingJob(jobId, true);
      utter.onerror = (event) => {
        if (
          req.generationId >= this.generationFloor &&
          event.error !== 'canceled' &&
          event.error !== 'interrupted'
        ) {
          this.lastNotice = 'Browser speechSynthesis playback failed.';
          this.emitStatus();
        }
        this.resolvePendingJob(jobId, false);
      };

      try {
        window.speechSynthesis.speak(utter);
      } catch (err) {
        this.lastNotice = `Browser speechSynthesis failed (${err instanceof Error ? err.message : String(err)}).`;
        this.emitStatus();
        this.resolvePendingJob(jobId, false);
      }
    });
  }

  private resolvePendingJob(jobId: string, played: boolean): void {
    const job = this.pendingJobs.get(jobId);
    if (!job) return;
    this.pendingJobs.delete(jobId);
    job.resolve(played && job.generationId >= this.generationFloor);
  }

  public cancelAll(): void {
    this.cancellationEpoch += 1;
    this.generationFloor += 1;

    for (const state of this.responseStates.values()) {
      this.cancelledResponseIds.add(state.responseId);
      if (this.cancelledResponseIds.size > 120) {
        const oldest = this.cancelledResponseIds.values().next().value;
        if (oldest) this.cancelledResponseIds.delete(oldest);
      }
    }

    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }

    this.kokoroWorker?.postMessage({
      type: 'cancel',
      generationId: this.generationFloor,
    });

    for (const jobId of Array.from(this.pendingJobs.keys())) {
      this.resolvePendingJob(jobId, false);
    }
    this.responseStates.clear();
    if (this.activeCount > 0) {
      this.activeCount = 0;
      for (const l of this.speakingListeners) l(false);
    }
  }

  public resetSession(): void {
    this.cancelAll();
    this.generationFloor = 0;
    this.kokoroWorker?.postMessage({ type: 'reset' });
  }

  public dispose(): void {
    this.cancelAll();
    this.statusListeners.clear();
    this.speakingListeners.clear();
    this.chunkPlaybackListeners.clear();
    this.responsePlaybackListeners.clear();
    if (this.kokoroWorker) {
      this.kokoroWorker.terminate();
      this.kokoroWorker = null;
    }
  }
}
