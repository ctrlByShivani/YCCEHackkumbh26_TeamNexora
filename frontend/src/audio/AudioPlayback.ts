import { computeRms, int16PcmToFloat32 } from './AudioResampler';

interface ScheduledChunk {
  source: AudioBufferSourceNode;
  responseId: string;
  generationId: number;
  startTime: number;
  endTime: number;
  onPlaybackComplete?: () => void;
  tracksResponseCompletion: boolean;
}

interface ResponsePlaybackState {
  responseId: string;
  generationId: number;
  pendingChunks: number;
  generationComplete: boolean;
  playedAudio: boolean;
}

export interface ResponsePlaybackCompleteEvent {
  responseId: string;
  generationId: number;
  playedAudio: boolean;
}

export class AudioPlaybackManager {
  private ctx: AudioContext | null = null;
  private gainNode: GainNode | null = null;
  private analyser: AnalyserNode | null = null;
  private timeDomainData: Float32Array<ArrayBuffer> | null = null;

  private scheduled: Set<ScheduledChunk> = new Set();
  private cancelledResponseIds: Set<string> = new Set();
  private minAcceptedGenerationId = 0;
  private nextPlayTime = 0;
  private discardedChunks = 0;
  private activeResponseId: string | null = null;
  private responseStates = new Map<string, ResponsePlaybackState>();

  private playbackStateListeners = new Set<(playing: boolean, responseId: string | null) => void>();
  private responseCompleteListeners = new Set<(event: ResponsePlaybackCompleteEvent) => void>();

  public onPlaybackStateChange(
    listener: (playing: boolean, responseId: string | null) => void
  ): () => void {
    this.playbackStateListeners.add(listener);
    return () => this.playbackStateListeners.delete(listener);
  }

  public onResponsePlaybackComplete(
    listener: (event: ResponsePlaybackCompleteEvent) => void
  ): () => void {
    this.responseCompleteListeners.add(listener);
    return () => this.responseCompleteListeners.delete(listener);
  }

  private notifyState(): void {
    const isPlaying = this.scheduled.size > 0;
    for (const l of this.playbackStateListeners) {
      l(isPlaying, this.activeResponseId);
    }
  }

  public async ensureContext(): Promise<AudioContext> {
    if (!this.ctx || this.ctx.state === 'closed') {
      this.ctx = new AudioContext({ latencyHint: 'interactive' });
      this.gainNode = this.ctx.createGain();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 512;
      this.timeDomainData = new Float32Array(this.analyser.fftSize);
      this.gainNode.connect(this.analyser);
      this.analyser.connect(this.ctx.destination);
      this.nextPlayTime = this.ctx.currentTime;
    }
    if (this.ctx.state === 'suspended') {
      await this.ctx.resume();
    }
    return this.ctx;
  }

  public enqueuePcm16(params: {
    pcmBytes: Uint8Array;
    sampleRate: number;
    responseId: string;
    generationId: number;
  }): boolean {
    const samples = int16PcmToFloat32(params.pcmBytes);
    return this.enqueueFloat32({
      samples,
      sampleRate: params.sampleRate,
      responseId: params.responseId,
      generationId: params.generationId,
    }, { tracksResponseCompletion: true });
  }

  public enqueueFloat32(params: {
    samples: Float32Array;
    sampleRate: number;
    responseId: string;
    generationId: number;
  }, options: { onPlaybackComplete?: () => void; tracksResponseCompletion?: boolean } = {}): boolean {
    if (
      params.generationId < this.minAcceptedGenerationId ||
      this.cancelledResponseIds.has(params.responseId)
    ) {
      this.discardedChunks += 1;
      return false;
    }

    if (params.samples.length === 0) return false;

    if (!this.ctx || !this.gainNode) {
      void this.ensureContext();
      if (!this.ctx || !this.gainNode) {
        this.discardedChunks += 1;
        return false;
      }
    }

    if (this.ctx.state === 'suspended') {
      void this.ctx.resume();
    }

    // Ensure gain is unmuted for valid new generation
    this.gainNode.gain.setValueAtTime(1.0, this.ctx.currentTime);

    const buffer = this.ctx.createBuffer(1, params.samples.length, params.sampleRate);
    buffer.getChannelData(0).set(params.samples);

    const source = this.ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(this.gainNode);

    const now = this.ctx.currentTime;
    const startTime = Math.max(now + 0.015, this.nextPlayTime);
    const endTime = startTime + buffer.duration;
    this.nextPlayTime = endTime;
    this.activeResponseId = params.responseId;

    const entry: ScheduledChunk = {
      source,
      responseId: params.responseId,
      generationId: params.generationId,
      startTime,
      endTime,
      onPlaybackComplete: options.onPlaybackComplete,
      tracksResponseCompletion: options.tracksResponseCompletion ?? false,
    };

    if (entry.tracksResponseCompletion) {
      const state = this.getOrCreateResponseState(params.responseId, params.generationId);
      if (!state) return false;
      state.pendingChunks += 1;
    }

    const wasEmpty = this.scheduled.size === 0;
    this.scheduled.add(entry);

    source.onended = () => {
      this.scheduled.delete(entry);
      if (entry.tracksResponseCompletion) {
        this.completeResponseChunk(entry.responseId, entry.generationId);
      }
      entry.onPlaybackComplete?.();
      if (this.scheduled.size === 0) {
        this.activeResponseId = null;
        this.notifyState();
      }
    };

    source.start(startTime);
    if (wasEmpty) {
      this.notifyState();
    }

    return true;
  }

  public markResponseGenerationComplete(responseId: string, generationId: number): void {
    const state = this.getOrCreateResponseState(responseId, generationId);
    if (!state) return;
    state.generationComplete = true;
    this.notifyResponseCompleteIfReady(state);
  }

  private getResponseKey(responseId: string, generationId: number): string {
    return `${responseId}\u0000${generationId}`;
  }

  private getOrCreateResponseState(
    responseId: string,
    generationId: number
  ): ResponsePlaybackState | null {
    const key = this.getResponseKey(responseId, generationId);
    const existing = this.responseStates.get(key);
    if (existing) return existing;
    if (generationId < this.minAcceptedGenerationId || this.cancelledResponseIds.has(responseId)) {
      return null;
    }
    const state: ResponsePlaybackState = {
      responseId,
      generationId,
      pendingChunks: 0,
      generationComplete: false,
      playedAudio: false,
    };
    this.responseStates.set(key, state);
    return state;
  }

  private completeResponseChunk(responseId: string, generationId: number): void {
    const state = this.responseStates.get(this.getResponseKey(responseId, generationId));
    if (!state) return;
    state.pendingChunks = Math.max(0, state.pendingChunks - 1);
    state.playedAudio = true;
    this.notifyResponseCompleteIfReady(state);
  }

  private notifyResponseCompleteIfReady(state: ResponsePlaybackState): void {
    if (!state.generationComplete || state.pendingChunks > 0) return;
    this.responseStates.delete(this.getResponseKey(state.responseId, state.generationId));
    const event = {
      responseId: state.responseId,
      generationId: state.generationId,
      playedAudio: state.playedAudio,
    };
    for (const listener of this.responseCompleteListeners) listener(event);
  }

  /**
   * Immediately cancels all scheduled and active audio playback in < 5ms without waiting for server.
   */
  public stopAllImmediate(params: {
    responseId?: string | null;
    generationFloor?: number;
  } = {}): number {
    const startMs = performance.now();

    if (params.responseId) {
      this.cancelledResponseIds.add(params.responseId);
      if (this.cancelledResponseIds.size > 120) {
        const oldest = this.cancelledResponseIds.values().next().value;
        if (oldest) this.cancelledResponseIds.delete(oldest);
      }
    }
    if (this.activeResponseId) {
      this.cancelledResponseIds.add(this.activeResponseId);
    }
    if (params.generationFloor !== undefined) {
      this.minAcceptedGenerationId = Math.max(this.minAcceptedGenerationId, params.generationFloor);
    }

    if (this.ctx && this.gainNode) {
      this.gainNode.gain.cancelScheduledValues(this.ctx.currentTime);
      this.gainNode.gain.setValueAtTime(0, this.ctx.currentTime);
    }

    const cancelledCount = this.scheduled.size;
    for (const chunk of this.scheduled) {
      this.cancelledResponseIds.add(chunk.responseId);
      chunk.source.onended = null;
      try {
        chunk.source.stop(0);
      } catch {
        // Ignore already stopped source
      }
      try {
        chunk.source.disconnect();
      } catch {
        // Ignore disconnect errors
      }
    }
    this.scheduled.clear();
    this.responseStates.clear();
    this.discardedChunks += cancelledCount;
    this.activeResponseId = null;

    if (this.ctx) {
      this.nextPlayTime = this.ctx.currentTime;
    }

    this.notifyState();
    return performance.now() - startMs;
  }

  public advanceGenerationFloor(nextMinGenerationId: number): void {
    this.minAcceptedGenerationId = Math.max(this.minAcceptedGenerationId, nextMinGenerationId);
  }

  public resetSession(): void {
    this.stopAllImmediate();
    this.minAcceptedGenerationId = 0;
  }

  public isResponseCancelled(responseId: string, generationId?: number): boolean {
    if (generationId !== undefined && generationId < this.minAcceptedGenerationId) return true;
    return this.cancelledResponseIds.has(responseId);
  }

  public getBufferedMs(): number {
    if (!this.ctx || this.scheduled.size === 0) return 0;
    return Math.max(0, Math.round((this.nextPlayTime - this.ctx.currentTime) * 1000));
  }

  public isPlaying(): boolean {
    return this.scheduled.size > 0;
  }

  public getOutputRms(): number {
    if (!this.analyser || !this.timeDomainData || this.scheduled.size === 0) {
      return 0;
    }
    this.analyser.getFloatTimeDomainData(this.timeDomainData);
    return computeRms(this.timeDomainData);
  }

  public getDiscardedCount(): number {
    return this.discardedChunks;
  }

  public incrementDiscarded(): void {
    this.discardedChunks += 1;
  }

  public async dispose(): Promise<void> {
    this.stopAllImmediate();
    if (this.ctx) {
      try {
        await this.ctx.close();
      } catch {
        // Ignore close errors
      }
      this.ctx = null;
      this.gainNode = null;
      this.analyser = null;
      this.timeDomainData = null;
    }
  }
}
