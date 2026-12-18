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
  resolve: () => void;
  generationId: number;
}

export class LocalTTSManager {
  private kokoroWorker: Worker | null = null;
  private kokoroStatus: 'idle' | 'loading' | 'ready' | 'unavailable' = 'idle';
  private generationFloor = 0;
  private pendingJobs = new Map<string, PendingJob>();
  private queue: Promise<void> = Promise.resolve();
  private lastNotice: string | null = null;
  private lastEngine = 'None (Gemini Native Audio)';
  private activeCount = 0;

  private statusListeners = new Set<(info: TtsStatusInfo) => void>();
  private speakingListeners = new Set<(speaking: boolean) => void>();

  constructor(private readonly playback: AudioPlaybackManager) {}

  public onStatusChange(listener: (info: TtsStatusInfo) => void): () => void {
    this.statusListeners.add(listener);
    return () => this.statusListeners.delete(listener);
  }

  public onSpeakingChange(listener: (speaking: boolean) => void): () => void {
    this.speakingListeners.add(listener);
    return () => this.speakingListeners.delete(listener);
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
    this.ensureKokoroWorker();
    this.kokoroWorker?.postMessage({ type: 'preload' });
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
          this.kokoroStatus = 'unavailable';
          this.lastNotice = `Kokoro 82M local TTS unavailable (${msg.message}); using browser speechSynthesis.`;
        }
        this.emitStatus();
        return;
      }

      if (msg.type === 'audio') {
        const job = this.pendingJobs.get(msg.jobId);
        this.pendingJobs.delete(msg.jobId);

        if (
          msg.generationId >= this.generationFloor &&
          !this.playback.isResponseCancelled(msg.responseId, msg.generationId)
        ) {
          this.playback.enqueueFloat32({
            samples: msg.samples as Float32Array,
            sampleRate: Number(msg.sampleRate ?? 24000),
            responseId: String(msg.responseId),
            generationId: Number(msg.generationId),
          });
        }
        job?.resolve();
        return;
      }

      if (msg.type === 'synth_error') {
        const job = this.pendingJobs.get(msg.jobId);
        this.pendingJobs.delete(msg.jobId);
        job?.resolve();
      }
    };

    worker.onerror = () => {
      this.kokoroStatus = 'unavailable';
      this.emitStatus();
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

    this.setActiveDelta(1);
    this.queue = this.queue.then(async () => {
      try {
        if (
          req.generationId < this.generationFloor ||
          this.playback.isResponseCancelled(req.responseId, req.generationId)
        ) {
          return;
        }

        const detectedLang = this.resolveLanguageForText(cleanText, req.language);

        // 1. Primary fallback TTS: Kokoro 82M ONNX for English when ready (preload triggered automatically)
        if (detectedLang === 'en' && this.kokoroStatus !== 'unavailable') {
          if (this.kokoroStatus === 'idle') {
            this.preloadKokoro();
          }
          if (this.kokoroStatus === 'ready') {
            this.lastEngine = 'Kokoro 82M ONNX (Local CPU WASM)';
            this.lastNotice = null;
            this.emitStatus();
            await this.speakWithKokoro({ ...req, text: cleanText });
            return;
          }
        }

        // 2. Secondary fallback TTS: Browser Speech Synthesis API with strict language voice matching
        await this.speakWithBrowserSpeech(cleanText, detectedLang, req);
      } finally {
        this.setActiveDelta(-1);
      }
    });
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

  private speakWithKokoro(req: TtsSpeakRequest): Promise<void> {
    this.ensureKokoroWorker();
    if (!this.kokoroWorker) return Promise.resolve();

    const jobId = `kok_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    return new Promise<void>((resolve) => {
      this.pendingJobs.set(jobId, { resolve, generationId: req.generationId });
      this.kokoroWorker?.postMessage({
        type: 'synthesize',
        jobId,
        text: req.text,
        responseId: req.responseId,
        generationId: req.generationId,
        voice: 'af_heart',
        speed: req.speed ?? 1.0,
      });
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
  ): Promise<void> {
    const selection = this.selectVoiceForLanguage(lang);

    if (selection.missingReason) {
      this.lastEngine = 'Text-only (Voice missing)';
      this.lastNotice = selection.missingReason;
      this.emitStatus();
      return Promise.resolve();
    }

    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      return Promise.resolve();
    }

    this.lastEngine = `Browser SpeechSynthesis (${selection.voice?.name ?? selection.langTag})`;
    this.lastNotice = null;
    this.emitStatus();

    return new Promise<void>((resolve) => {
      if (req.generationId < this.generationFloor) {
        resolve();
        return;
      }

      const utter = new SpeechSynthesisUtterance(text);
      utter.lang = selection.langTag;
      if (selection.voice) utter.voice = selection.voice;
      utter.rate = req.speed ?? 1.0;

      const finish = () => resolve();
      utter.onend = finish;
      utter.onerror = finish;

      window.speechSynthesis.speak(utter);
    });
  }

  public cancelAll(): void {
    this.generationFloor += 1;

    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }

    this.kokoroWorker?.postMessage({
      type: 'cancel',
      generationId: this.generationFloor,
    });

    for (const [, job] of this.pendingJobs) {
      job.resolve();
    }
    this.pendingJobs.clear();
    if (this.activeCount > 0) {
      this.activeCount = 0;
      for (const l of this.speakingListeners) l(false);
    }
  }

  public dispose(): void {
    this.cancelAll();
    this.statusListeners.clear();
    if (this.kokoroWorker) {
      this.kokoroWorker.terminate();
      this.kokoroWorker = null;
    }
  }
}
