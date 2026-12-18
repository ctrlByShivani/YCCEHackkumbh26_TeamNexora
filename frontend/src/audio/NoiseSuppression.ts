import { NoiseSuppressorWorklet_Name } from '@timephy/rnnoise-wasm';
import NoiseSuppressorWorkletUrl from '@timephy/rnnoise-wasm/NoiseSuppressorWorklet?worker&url';

export interface NoiseSuppressionHandle {
  node: AudioWorkletNode | null;
  rnnoiseActive: boolean;
  reason?: string;
}

/**
 * Loads RNNoise WASM AudioWorklet when sample rate is compatible (48 kHz)
 * and noise cancellation is enabled.
 */
export async function createRnnoiseNode(
  audioContext: AudioContext,
  enabled: boolean
): Promise<NoiseSuppressionHandle> {
  if (!enabled) {
    return { node: null, rnnoiseActive: false, reason: 'Disabled by user' };
  }

  // RNNoise expects 48 kHz 480-sample (10 ms) frames
  if (audioContext.sampleRate !== 48000) {
    return {
      node: null,
      rnnoiseActive: false,
      reason: `AudioContext sampleRate is ${audioContext.sampleRate}Hz (RNNoise requires 48000Hz); using browser NS + adaptive gate`,
    };
  }

  try {
    await audioContext.audioWorklet.addModule(NoiseSuppressorWorkletUrl);
    const node = new AudioWorkletNode(audioContext, NoiseSuppressorWorklet_Name, {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      outputChannelCount: [1],
    });
    return { node, rnnoiseActive: true };
  } catch (err) {
    return {
      node: null,
      rnnoiseActive: false,
      reason: err instanceof Error ? err.message : 'RNNoise worklet initialization failed',
    };
  }
}
