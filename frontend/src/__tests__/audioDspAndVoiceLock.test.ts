import { describe, expect, it, vi } from 'vitest';
import {
  computeRms,
  float32ToInt16Pcm,
  int16PcmToFloat32,
  resampleLinear,
} from '../audio/AudioResampler';
import { AudioPlaybackManager } from '../audio/AudioPlayback';
import { LocalTTSManager } from '../audio/LocalTTS';
import { cosineSimilarity } from '../audio/SpeakerVerification';
import { extractLogFbank80 } from '../workers/voiceLock.worker';

describe('Audio DSP, Voice Lock Features, and Multilingual TTS Safety', () => {
  it('converts Float32 <-> Int16 PCM accurately and resamples audio cleanly', () => {
    const input = new Float32Array([0, 0.5, -0.5, 1.2, -1.2]);
    const int16 = float32ToInt16Pcm(input);
    expect(int16[3]).toBe(32767); // Clipped safely
    expect(int16[4]).toBe(-32768);

    const bytes = new Uint8Array(int16.buffer);
    const back = int16PcmToFloat32(bytes);
    expect(Math.abs(back[1] - 0.5)).toBeLessThan(0.001);

    const resampled = resampleLinear(new Float32Array(480), 48000, 16000);
    expect(resampled.length).toBe(160);
    expect(computeRms(new Float32Array([0.3, -0.3]))).toBeCloseTo(0.3, 4);
  });

  it('computes 80-bin CMVN log-Fbank features and cosine similarity cleanly', () => {
    const samples = new Float32Array(16000);
    for (let i = 0; i < samples.length; i++) {
      samples[i] = 0.2 * Math.sin((2 * Math.PI * 220 * i) / 16000);
    }
    const { feats, numFrames } = extractLogFbank80(samples);
    expect(numFrames).toBeGreaterThan(90);
    expect(feats.length).toBe(numFrames * 80);

    // Identical speaker embeddings -> ~1.0; orthogonal -> 0.0
    expect(cosineSimilarity([1, 2, 3], [1, 2, 3])).toBeCloseTo(1.0, 5);
    expect(cosineSimilarity([1, 0, 0], [0, 1, 0])).toBeCloseTo(0.0, 5);
  });

  it('refuses to speak Marathi text with an English voice when no mr-IN system voice exists', async () => {
    const speakSpy = vi.fn();
    vi.stubGlobal('speechSynthesis', {
      cancel: vi.fn(),
      speak: speakSpy,
      getVoices: () => [
        { name: 'Microsoft David', lang: 'en-US' } as SpeechSynthesisVoice,
      ],
    });

    const playback = new AudioPlaybackManager();
    const tts = new LocalTTSManager(playback);

    tts.speakChunk({
      text: 'प्रकाशसंश्लेषण ही प्रक्रिया आहे.',
      language: 'mr',
      responseId: 'r_mr',
      generationId: 0,
    });

    await new Promise((r) => setTimeout(r, 30));
    expect(speakSpy).not.toHaveBeenCalled();
    expect(tts.getStatus().notice).toContain('No Marathi (mr-IN) voice');
  });
});
