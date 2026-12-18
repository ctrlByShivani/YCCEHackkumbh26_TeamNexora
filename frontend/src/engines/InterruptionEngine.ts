import type { AudioPlaybackManager } from '../audio/AudioPlayback';
import type { LocalTTSManager } from '../audio/LocalTTS';

export interface InterruptionResult {
  triggered: boolean;
  localCancellationMs: number;
  endToEndLatencyMs: number;
  generationId: number;
  interruptedResponseId: string | null;
}

export class InterruptionEngine {
  private generationId = 0;
  private candidateSpeechOnsetMs: number | null = null;
  private candidateFrames = 0;
  private minBargeInFrames = 3; // ~96ms at 32ms/frame
  private bargeInProbThreshold = 0.72;

  constructor(
    private readonly playback: AudioPlaybackManager,
    private readonly localTts: LocalTTSManager
  ) {}

  public getGenerationId(): number {
    return this.generationId;
  }

  public bumpGeneration(): number {
    this.generationId += 1;
    return this.generationId;
  }

  public resetCandidate(): void {
    this.candidateSpeechOnsetMs = null;
    this.candidateFrames = 0;
  }

  public updateThresholds(params: {
    baseThreshold: number;
    minSpeechMs: number;
  }): void {
    // Require slightly stronger confirmation during active speaker output to reduce speaker echo false trips
    this.bargeInProbThreshold = Math.min(0.88, Math.max(params.baseThreshold, 0.78));
    this.minBargeInFrames = Math.max(3, Math.ceil(params.minSpeechMs / 32));
  }

  /**
   * Evaluates a single VAD frame while the tutor is speaking or processing.
   * Fires local cancellation immediately (< 50ms) once speech is confirmed.
   */
  public evaluateDuringTutorOutput(params: {
    speechProbability: number;
    gateOpen: boolean;
    capturedAtMs: number;
    activeResponseId: string | null;
    isTutorOutputActive: boolean;
  }): InterruptionResult | null {
    if (!params.isTutorOutputActive) {
      this.resetCandidate();
      return null;
    }

    const strongVoice =
      params.speechProbability >= this.bargeInProbThreshold &&
      (params.gateOpen || params.speechProbability >= 0.88);

    if (!strongVoice) {
      this.resetCandidate();
      return null;
    }

    if (this.candidateSpeechOnsetMs === null) {
      this.candidateSpeechOnsetMs = params.capturedAtMs;
    }
    this.candidateFrames += 1;

    // Fast-path: very high confidence (>= 0.88) triggers after 2 frames (~64ms);
    // normal confidence triggers after minBargeInFrames (~96ms)
    const requiredFrames =
      params.speechProbability >= 0.88 ? Math.min(2, this.minBargeInFrames) : this.minBargeInFrames;

    if (this.candidateFrames < requiredFrames) {
      return null;
    }

    const onsetMs = this.candidateSpeechOnsetMs;
    this.resetCandidate();

    return this.executeImmediateCancel(params.activeResponseId, onsetMs);
  }

  public executeImmediateCancel(
    activeResponseId: string | null,
    speechOnsetMs: number = performance.now()
  ): InterruptionResult {
    const cancelStartMs = performance.now();
    this.generationId += 1;

    // 1. Cancel local Web Audio playback queue & scheduled AudioBufferSourceNodes
    this.playback.stopAllImmediate({
      responseId: activeResponseId,
    });

    // 2. Cancel Kokoro TTS worker queue & browser speechSynthesis.cancel()
    this.localTts.cancelAll();

    const nowMs = performance.now();
    const localCancellationMs = Math.max(0.1, Number((nowMs - cancelStartMs).toFixed(2)));
    const endToEndLatencyMs = Math.max(localCancellationMs, Number((nowMs - speechOnsetMs).toFixed(1)));

    return {
      triggered: true,
      localCancellationMs,
      endToEndLatencyMs,
      generationId: this.generationId,
      interruptedResponseId: activeResponseId,
    };
  }
}
