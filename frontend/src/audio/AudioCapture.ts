import { createRnnoiseNode } from './NoiseSuppression';
import type { NoiseSuppressionStrength } from '../types/tutor';

export interface CaptureConfig {
  noiseCancellation: boolean;
  noiseStrength: NoiseSuppressionStrength;
  autoGainControl: boolean;
}

export interface CapturedFramePayload {
  frame: Float32Array;
  rawRms: number;
  gatedRms: number;
  noiseFloor: number;
  gateOpen: boolean;
  capturedAtMs: number;
}

export interface AppliedCaptureInfo {
  echoCancellation?: boolean;
  noiseSuppression?: boolean;
  autoGainControl?: boolean;
  sampleRate?: number;
  rnnoiseActive: boolean;
  rnnoiseNote?: string;
}

export class AudioCaptureManager {
  private stream: MediaStream | null = null;
  private audioContext: AudioContext | null = null;
  private sourceNode: MediaStreamAudioSourceNode | null = null;
  private rnnoiseNode: AudioWorkletNode | null = null;
  private captureNode: AudioWorkletNode | null = null;
  private silentSink: GainNode | null = null;

  private muted = false;
  private frameListeners = new Set<(payload: CapturedFramePayload) => void>();

  public onFrame(listener: (payload: CapturedFramePayload) => void): () => void {
    this.frameListeners.add(listener);
    return () => this.frameListeners.delete(listener);
  }

  public async start(cfg: CaptureConfig): Promise<AppliedCaptureInfo> {
    await this.stop();

    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('Browser microphone API (getUserMedia) is unavailable. Use HTTPS or localhost.');
    }

    // Request 48kHz AudioContext so RNNoise WASM runs natively without resampling artifacts
    const ctx = new AudioContext({ sampleRate: 48000, latencyHint: 'interactive' });
    this.audioContext = ctx;
    if (ctx.state === 'suspended') {
      await ctx.resume();
    }

    // Avoid double aggressive noise suppression unless browser NS is explicitly desired
    const useBrowserNs = cfg.noiseCancellation && cfg.noiseStrength === 'aggressive';

    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: useBrowserNs || !cfg.noiseCancellation ? cfg.noiseCancellation : false,
        autoGainControl: cfg.autoGainControl,
        channelCount: 1,
      },
    });
    this.stream = stream;

    const track = stream.getAudioTracks()[0];
    const applied = track?.getSettings?.() ?? {};

    this.sourceNode = ctx.createMediaStreamSource(stream);
    await ctx.audioWorklet.addModule('/worklets/capture-processor.js');

    this.captureNode = new AudioWorkletNode(ctx, 'capture-and-gate-processor', {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      outputChannelCount: [1],
    });

    this.captureNode.port.postMessage({
      type: 'config',
      noiseGateEnabled: cfg.noiseCancellation && cfg.noiseStrength !== 'off',
      strength: cfg.noiseCancellation ? cfg.noiseStrength : 'off',
      muted: this.muted,
    });

    this.captureNode.port.onmessage = (event: MessageEvent) => {
      const data = event.data;
      if (!data || data.type !== 'frame') return;
      const payload: CapturedFramePayload = {
        frame: data.frame as Float32Array,
        rawRms: data.rawRms as number,
        gatedRms: data.gatedRms as number,
        noiseFloor: data.noiseFloor as number,
        gateOpen: Boolean(data.gateOpen),
        capturedAtMs: performance.now(),
      };
      for (const listener of this.frameListeners) {
        listener(payload);
      }
    };

    const rnnoise = await createRnnoiseNode(ctx, cfg.noiseCancellation && cfg.noiseStrength !== 'off');
    this.rnnoiseNode = rnnoise.node;

    // Keep graph active via zero-gain sink (required by Chromium AudioWorklet scheduler)
    this.silentSink = ctx.createGain();
    this.silentSink.gain.value = 0;

    if (this.rnnoiseNode) {
      this.sourceNode.connect(this.rnnoiseNode);
      this.rnnoiseNode.connect(this.captureNode);
    } else {
      this.sourceNode.connect(this.captureNode);
    }

    this.captureNode.connect(this.silentSink);
    this.silentSink.connect(ctx.destination);

    return {
      echoCancellation: applied.echoCancellation,
      noiseSuppression: applied.noiseSuppression,
      autoGainControl: applied.autoGainControl,
      sampleRate: ctx.sampleRate,
      rnnoiseActive: rnnoise.rnnoiseActive,
      rnnoiseNote: rnnoise.reason,
    };
  }

  public updateGateConfig(cfg: Pick<CaptureConfig, 'noiseCancellation' | 'noiseStrength'>): void {
    this.captureNode?.port.postMessage({
      type: 'config',
      noiseGateEnabled: cfg.noiseCancellation && cfg.noiseStrength !== 'off',
      strength: cfg.noiseCancellation ? cfg.noiseStrength : 'off',
    });
  }

  public setMuted(muted: boolean): void {
    this.muted = muted;
    this.captureNode?.port.postMessage({
      type: 'config',
      muted,
    });
    if (this.stream) {
      for (const track of this.stream.getAudioTracks()) {
        track.enabled = !muted;
      }
    }
  }

  public isMuted(): boolean {
    return this.muted;
  }

  public async stop(): Promise<void> {
    if (this.captureNode) {
      this.captureNode.port.onmessage = null;
      this.captureNode.disconnect();
      this.captureNode = null;
    }
    if (this.rnnoiseNode) {
      this.rnnoiseNode.disconnect();
      this.rnnoiseNode = null;
    }
    if (this.sourceNode) {
      this.sourceNode.disconnect();
      this.sourceNode = null;
    }
    if (this.silentSink) {
      this.silentSink.disconnect();
      this.silentSink = null;
    }
    if (this.stream) {
      for (const track of this.stream.getTracks()) {
        track.stop();
      }
      this.stream = null;
    }
    if (this.audioContext) {
      try {
        await this.audioContext.close();
      } catch {
        // Ignore already-closed AudioContext
      }
      this.audioContext = null;
    }
  }
}
