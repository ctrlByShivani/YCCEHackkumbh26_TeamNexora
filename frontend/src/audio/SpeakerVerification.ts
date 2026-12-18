const PROFILE_STORAGE_KEY = 'tutor_ai_voice_profile_v1';

export interface StoredVoiceProfile {
  embedding: number[];
  enrolledAtIso: string;
  sampleSeconds: number;
  model: string;
}

export function cosineSimilarity(a: number[] | Float32Array, b: number[] | Float32Array): number {
  if (a.length === 0 || a.length !== b.length) return 0;
  let dot = 0;
  let normA = 0;
  let normB = 0;
  for (let i = 0; i < a.length; i++) {
    dot += a[i] * b[i];
    normA += a[i] * a[i];
    normB += b[i] * b[i];
  }
  const denom = Math.sqrt(normA) * Math.sqrt(normB);
  return denom > 0 ? dot / denom : 0;
}

export class SpeakerVerificationManager {
  private worker: Worker | null = null;
  private profile: StoredVoiceProfile | null = null;
  private ready = false;
  private loading = false;
  private pendingRequests = new Map<
    string,
    { resolve: (emb: number[]) => void; reject: (err: Error) => void }
  >();

  constructor() {
    this.profile = this.loadProfile();
  }

  public loadProfile(): StoredVoiceProfile | null {
    try {
      const raw = localStorage.getItem(PROFILE_STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw) as StoredVoiceProfile;
      if (Array.isArray(parsed.embedding) && parsed.embedding.length >= 64) {
        return parsed;
      }
      return null;
    } catch {
      return null;
    }
  }

  public hasProfile(): boolean {
    return this.profile !== null;
  }

  public getProfile(): StoredVoiceProfile | null {
    return this.profile;
  }

  public deleteProfile(): void {
    this.profile = null;
    try {
      localStorage.removeItem(PROFILE_STORAGE_KEY);
    } catch {
      // Ignore storage errors
    }
  }

  public isModelReady(): boolean {
    return this.ready;
  }

  public isLoading(): boolean {
    return this.loading;
  }

  private ensureWorker(): Worker {
    if (this.worker) return this.worker;
    const worker = new Worker(new URL('../workers/voiceLock.worker.ts', import.meta.url), {
      type: 'module',
    });

    worker.onmessage = (event: MessageEvent) => {
      const msg = event.data;
      if (!msg || typeof msg !== 'object') return;

      if (msg.type === 'status') {
        if (msg.status === 'loading') this.loading = true;
        if (msg.status === 'ready') {
          this.loading = false;
          this.ready = true;
        }
        return;
      }

      if (msg.type === 'embedding') {
        this.loading = false;
        this.ready = true;
        const req = this.pendingRequests.get(msg.requestId);
        this.pendingRequests.delete(msg.requestId);
        req?.resolve(msg.embedding as number[]);
        return;
      }

      if (msg.type === 'error') {
        this.loading = false;
        const req = msg.requestId ? this.pendingRequests.get(msg.requestId) : null;
        if (msg.requestId) this.pendingRequests.delete(msg.requestId);
        req?.reject(new Error(String(msg.message ?? 'Speaker verification failed')));
      }
    };

    this.worker = worker;
    return worker;
  }

  public async preload(): Promise<void> {
    if (this.ready || this.loading) return;
    this.loading = true;
    const worker = this.ensureWorker();
    worker.postMessage({ type: 'preload' });
  }

  public async extractEmbedding(samples16k: Float32Array, purpose: 'enroll' | 'verify'): Promise<number[]> {
    const worker = this.ensureWorker();
    const requestId = `vl_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    const copy = new Float32Array(samples16k);

    return new Promise<number[]>((resolve, reject) => {
      this.pendingRequests.set(requestId, { resolve, reject });
      worker.postMessage(
        {
          type: 'embed',
          requestId,
          purpose,
          audio: copy,
        },
        [copy.buffer]
      );
    });
  }

  public async enroll(samples16k: Float32Array): Promise<StoredVoiceProfile> {
    const embedding = await this.extractEmbedding(samples16k, 'enroll');
    const profile: StoredVoiceProfile = {
      embedding,
      enrolledAtIso: new Date().toISOString(),
      sampleSeconds: Number((samples16k.length / 16000).toFixed(1)),
      model: 'Wespeaker/wespeaker-voxceleb-ecapa-tdnn512',
    };
    this.profile = profile;
    try {
      localStorage.setItem(PROFILE_STORAGE_KEY, JSON.stringify(profile));
    } catch {
      // Ignore storage failure
    }
    return profile;
  }

  public async verify(
    samples16k: Float32Array,
    threshold = 0.58
  ): Promise<{ matched: boolean; similarity: number }> {
    if (!this.profile) {
      return { matched: true, similarity: 1 };
    }
    const candidate = await this.extractEmbedding(samples16k, 'verify');
    const similarity = Number(cosineSimilarity(this.profile.embedding, candidate).toFixed(3));
    return {
      matched: similarity >= threshold,
      similarity,
    };
  }

  public dispose(): void {
    for (const [, p] of this.pendingRequests) {
      p.reject(new Error('Speaker verification disposed'));
    }
    this.pendingRequests.clear();
    if (this.worker) {
      this.worker.postMessage({ type: 'dispose' });
      this.worker.terminate();
      this.worker = null;
    }
    this.ready = false;
    this.loading = false;
  }
}
