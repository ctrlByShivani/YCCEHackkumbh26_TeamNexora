import type { LanguagePreference } from '../types/tutor';

interface TranscriptionResult {
  text: string;
  latencyMs: number;
}

type WorkerReply =
  | { type: 'ready' }
  | { type: 'result'; id: number; text: string; latencyMs: number }
  | { type: 'error'; id?: number; message: string };

export class LocalSpeechToText {
  private worker: Worker | null = null;
  private nextId = 1;
  private readyPromise: Promise<void> | null = null;
  private readyResolve: (() => void) | null = null;
  private readyReject: ((error: Error) => void) | null = null;
  private pending = new Map<number, {
    resolve: (result: TranscriptionResult) => void;
    reject: (error: Error) => void;
  }>();

  private ensureWorker(): Promise<void> {
    if (this.readyPromise) return this.readyPromise;

    this.readyPromise = new Promise<void>((resolve, reject) => {
      this.readyResolve = resolve;
      this.readyReject = reject;
      const worker = new Worker(new URL('../workers/speech-to-text.worker.ts', import.meta.url), {
        type: 'module',
      });
      this.worker = worker;
      worker.onmessage = (event: MessageEvent<WorkerReply>) => {
        const message = event.data;
        if (message.type === 'ready') {
          this.readyResolve?.();
          this.readyResolve = null;
          this.readyReject = null;
          return;
        }
        if (message.type === 'error' && message.id === undefined) {
          const error = new Error(message.message);
          this.readyReject?.(error);
          this.readyResolve = null;
          this.readyReject = null;
          this.worker?.terminate();
          this.worker = null;
          this.readyPromise = null;
          return;
        }
        if (message.id === undefined) return;
        if (message.type === 'result' || (message.type === 'error' && message.id !== undefined)) {
          const pending = this.pending.get(message.id);
          if (!pending) return;
          this.pending.delete(message.id);
          if (message.type === 'result') {
            pending.resolve({ text: message.text, latencyMs: message.latencyMs });
          } else {
            pending.reject(new Error(message.message));
          }
        }
      };
      worker.onerror = (event) => {
        const error = new Error(event.message || 'Local speech recognition worker failed.');
        this.readyReject?.(error);
        this.readyResolve = null;
        this.readyReject = null;
        this.readyPromise = null;
        this.worker?.terminate();
        this.worker = null;
        for (const item of this.pending.values()) item.reject(error);
        this.pending.clear();
      };
      worker.postMessage({ type: 'preload' });
    });

    return this.readyPromise;
  }

  public async preload(): Promise<void> {
    await this.ensureWorker();
  }

  public async transcribe(
    audio: Float32Array,
    language: LanguagePreference
  ): Promise<TranscriptionResult> {
    await this.ensureWorker();
    if (!this.worker) throw new Error('Local speech recognition worker is unavailable.');

    const id = this.nextId++;
    const samples = audio.slice();
    return new Promise<TranscriptionResult>((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.worker?.postMessage({ type: 'transcribe', id, samples, language }, [samples.buffer]);
    });
  }

  public dispose(): void {
    this.worker?.terminate();
    this.worker = null;
    this.readyPromise = null;
    this.readyResolve = null;
    this.readyReject = null;
    const error = new Error('Local speech recognition stopped.');
    for (const item of this.pending.values()) item.reject(error);
    this.pending.clear();
  }
}
