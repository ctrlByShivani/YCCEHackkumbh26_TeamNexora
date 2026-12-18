import { float32ToInt16Pcm } from './AudioResampler';

export interface VadConfig {
  speechThreshold: number; // default 0.65
  negativeThreshold: number; // default 0.35
  minSpeechMs: number; // default 100
  preRollMs: number; // default 300
}

export interface VadFrameResult {
  seq: number;
  capturedAtMs: number;
  speechProbability: number;
  isSpeechFrame: boolean;
  onsetJustConfirmed: boolean;
  inSpeechSegment: boolean;
  rawRms: number;
  gatedRms: number;
  noiseFloor: number;
  gateOpen: boolean;
  inferenceMs: number;
  frameFloat32: Float32Array;
  frameInt16: Int16Array;
  preRollInt16Chunks: Int16Array[];
}

export class VoiceActivityDetector {
  private worker: Worker | null = null;
  private readyPromise: Promise<void> | null = null;
  private seq = 0;

  private cfg: VadConfig;
  private preRollBuffer: Int16Array[] = [];
  private candidateSpeechFrames: Int16Array[] = [];
  private consecutiveSpeechMs = 0;
  private inSpeechSegment = false;
  private frameDurationMs = 32; // 512 samples @ 16kHz

  private listeners = new Set<(res: VadFrameResult) => void>();
  private errorListeners = new Set<(err: string) => void>();

  constructor(initialConfig: Partial<VadConfig> = {}) {
    this.cfg = {
      speechThreshold: initialConfig.speechThreshold ?? 0.65,
      negativeThreshold: initialConfig.negativeThreshold ?? 0.35,
      minSpeechMs: initialConfig.minSpeechMs ?? 100,
      preRollMs: initialConfig.preRollMs ?? 300,
    };
  }

  public updateConfig(patch: Partial<VadConfig>): void {
    this.cfg = { ...this.cfg, ...patch };
  }

  public onResult(listener: (res: VadFrameResult) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  public onError(listener: (err: string) => void): () => void {
    this.errorListeners.add(listener);
    return () => this.errorListeners.delete(listener);
  }

  public async init(): Promise<void> {
    if (this.readyPromise) return this.readyPromise;

    this.readyPromise = new Promise<void>((resolve, reject) => {
      const worker = new Worker(new URL('../workers/vad.worker.ts', import.meta.url), {
        type: 'module',
      });
      this.worker = worker;

      const handleMessage = (event: MessageEvent) => {
        const msg = event.data;
        if (!msg || typeof msg !== 'object') return;

        if (msg.type === 'ready') {
          resolve();
          return;
        }
        if (msg.type === 'error') {
          const errStr = String(msg.message ?? 'VAD worker error');
          for (const l of this.errorListeners) l(errStr);
          reject(new Error(errStr));
          return;
        }
        if (msg.type === 'vad_result') {
          this.handleWorkerResult(msg);
        }
      };

      worker.onmessage = handleMessage;
      worker.onerror = (ev) => {
        const errStr = ev.message || 'VAD worker crashed';
        for (const l of this.errorListeners) l(errStr);
        reject(new Error(errStr));
      };

      worker.postMessage({
        type: 'init',
        modelUrl: '/vad/silero_vad_v5.onnx',
        wasmBasePath: '/vad/',
      });
    });

    return this.readyPromise;
  }

  public processAudioFrame(params: {
    frame: Float32Array;
    rawRms: number;
    gatedRms: number;
    noiseFloor: number;
    gateOpen: boolean;
    capturedAtMs: number;
  }): void {
    if (!this.worker) return;
    const seq = ++this.seq;
    this.worker.postMessage(
      {
        type: 'frame',
        seq,
        frame: params.frame,
        rawRms: params.rawRms,
        gatedRms: params.gatedRms,
        noiseFloor: params.noiseFloor,
        gateOpen: params.gateOpen,
        capturedAtMs: params.capturedAtMs,
      },
      [params.frame.buffer]
    );
  }

  private handleWorkerResult(msg: {
    seq: number;
    capturedAtMs: number;
    rawRms: number;
    gatedRms: number;
    noiseFloor: number;
    gateOpen: boolean;
    speechProbability: number;
    inferenceMs: number;
    frame: Float32Array;
  }): void {
    const frameFloat32 = msg.frame;
    const frameInt16 = float32ToInt16Pcm(frameFloat32);
    const maxPreRollFrames = Math.max(1, Math.ceil(this.cfg.preRollMs / this.frameDurationMs));

    const prob = msg.speechProbability;
    let isSpeechFrame = false;
    let onsetJustConfirmed = false;
    let preRollInt16Chunks: Int16Array[] = [];

    if (!this.inSpeechSegment) {
      if (prob >= this.cfg.speechThreshold && (msg.gateOpen || prob >= 0.82)) {
        isSpeechFrame = true;
        this.consecutiveSpeechMs += this.frameDurationMs;
        this.candidateSpeechFrames.push(frameInt16);

        if (this.consecutiveSpeechMs >= this.cfg.minSpeechMs) {
          this.inSpeechSegment = true;
          onsetJustConfirmed = true;
          preRollInt16Chunks = [...this.preRollBuffer, ...this.candidateSpeechFrames];
          this.preRollBuffer = [];
          this.candidateSpeechFrames = [];
        }
      } else {
        // Decay short glitches and keep rolling pre-roll buffer
        this.consecutiveSpeechMs = 0;
        if (this.candidateSpeechFrames.length > 0) {
          for (const f of this.candidateSpeechFrames) {
            this.pushPreRoll(f, maxPreRollFrames);
          }
          this.candidateSpeechFrames = [];
        }
        this.pushPreRoll(frameInt16, maxPreRollFrames);
      }
    } else {
      // Already in an active speech segment: use negativeThreshold hysteresis
      isSpeechFrame = prob >= this.cfg.negativeThreshold;
    }

    const result: VadFrameResult = {
      seq: msg.seq,
      capturedAtMs: msg.capturedAtMs,
      speechProbability: prob,
      isSpeechFrame,
      onsetJustConfirmed,
      inSpeechSegment: this.inSpeechSegment,
      rawRms: msg.rawRms,
      gatedRms: msg.gatedRms,
      noiseFloor: msg.noiseFloor,
      gateOpen: msg.gateOpen,
      inferenceMs: msg.inferenceMs,
      frameFloat32,
      frameInt16,
      preRollInt16Chunks,
    };

    for (const listener of this.listeners) {
      listener(result);
    }
  }

  private pushPreRoll(chunk: Int16Array, maxFrames: number): void {
    this.preRollBuffer.push(chunk);
    if (this.preRollBuffer.length > maxFrames) {
      this.preRollBuffer.shift();
    }
  }

  public endSpeechSegment(): void {
    this.inSpeechSegment = false;
    this.consecutiveSpeechMs = 0;
    this.candidateSpeechFrames = [];
  }

  public reset(): void {
    this.endSpeechSegment();
    this.preRollBuffer = [];
    this.worker?.postMessage({ type: 'reset' });
  }

  public async dispose(): Promise<void> {
    this.listeners.clear();
    this.errorListeners.clear();
    if (this.worker) {
      this.worker.postMessage({ type: 'dispose' });
      this.worker.terminate();
      this.worker = null;
    }
    this.readyPromise = null;
  }
}
