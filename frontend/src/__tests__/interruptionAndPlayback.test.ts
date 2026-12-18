import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AudioPlaybackManager } from '../audio/AudioPlayback';
import { LocalTTSManager } from '../audio/LocalTTS';
import { InterruptionEngine } from '../engines/InterruptionEngine';

function createMockAudioContext() {
  const stopFns: Array<ReturnType<typeof vi.fn>> = [];
  const mockCtx = {
    currentTime: 1.0,
    state: 'running' as const,
    resume: vi.fn().mockResolvedValue(undefined),
    close: vi.fn().mockResolvedValue(undefined),
    createGain: () => ({
      gain: {
        value: 1,
        setValueAtTime: vi.fn(),
        cancelScheduledValues: vi.fn(),
      },
      connect: vi.fn(),
      disconnect: vi.fn(),
    }),
    createAnalyser: () => ({
      fftSize: 512,
      connect: vi.fn(),
      getFloatTimeDomainData: vi.fn(),
    }),
    createBuffer: (_ch: number, len: number, sr: number) => ({
      duration: len / sr,
      getChannelData: () => new Float32Array(len),
    }),
    createBufferSource: () => {
      const stop = vi.fn();
      stopFns.push(stop);
      return {
        buffer: null,
        connect: vi.fn(),
        disconnect: vi.fn(),
        start: vi.fn(),
        stop,
        onended: null,
      };
    },
    destination: {},
  };
  return { mockCtx, stopFns };
}

describe('Sub-500ms InterruptionEngine & Cancellable Playback', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('cancels queued audio and speechSynthesis in < 50ms and rejects stale chunks', async () => {
    const { mockCtx, stopFns } = createMockAudioContext();
    vi.stubGlobal('AudioContext', vi.fn(() => mockCtx));
    const cancelSpy = vi.fn();
    vi.stubGlobal('speechSynthesis', { cancel: cancelSpy, getVoices: () => [], speak: vi.fn() });

    const playback = new AudioPlaybackManager();
    await playback.ensureContext();
    const tts = new LocalTTSManager(playback);
    const engine = new InterruptionEngine(playback, tts);

    // Enqueue 3 chunks for resp_1 (generation 0)
    const pcm = new Uint8Array(4800); // 100ms @ 24kHz
    expect(
      playback.enqueuePcm16({ pcmBytes: pcm, sampleRate: 24000, responseId: 'resp_1', generationId: 0 })
    ).toBe(true);
    expect(
      playback.enqueuePcm16({ pcmBytes: pcm, sampleRate: 24000, responseId: 'resp_1', generationId: 0 })
    ).toBe(true);

    const onsetMs = performance.now() - 35; // Simulate 35ms VAD confirmation window
    const res = engine.executeImmediateCancel('resp_1', onsetMs);

    expect(res.triggered).toBe(true);
    expect(res.localCancellationMs).toBeLessThan(50);
    expect(res.endToEndLatencyMs).toBeLessThan(500);
    expect(cancelSpy).toHaveBeenCalledTimes(1);
    expect(stopFns.every((fn) => fn.mock.calls.length === 1)).toBe(true);
    expect(playback.isPlaying()).toBe(false);

    // Trailing stale audio chunk from resp_1 MUST be discarded
    const acceptedStale = playback.enqueuePcm16({
      pcmBytes: pcm,
      sampleRate: 24000,
      responseId: 'resp_1',
      generationId: 0,
    });
    expect(acceptedStale).toBe(false);
    expect(playback.getDiscardedCount()).toBeGreaterThanOrEqual(3);
  });

  it('handles 10 rapid sequential interruptions with bounded state and zero stale playback', async () => {
    const { mockCtx } = createMockAudioContext();
    vi.stubGlobal('AudioContext', vi.fn(() => mockCtx));
    vi.stubGlobal('speechSynthesis', { cancel: vi.fn(), getVoices: () => [], speak: vi.fn() });

    const playback = new AudioPlaybackManager();
    await playback.ensureContext();
    const tts = new LocalTTSManager(playback);
    const engine = new InterruptionEngine(playback, tts);
    engine.updateThresholds({ baseThreshold: 0.65, minSpeechMs: 96 });

    const pcm = new Uint8Array(2400);
    for (let i = 1; i <= 10; i++) {
      const respId = `resp_${i}`;
      const gen = engine.getGenerationId();
      expect(
        playback.enqueuePcm16({ pcmBytes: pcm, sampleRate: 24000, responseId: respId, generationId: gen })
      ).toBe(true);

      const cancelRes = engine.executeImmediateCancel(respId, performance.now());
      expect(cancelRes.localCancellationMs).toBeLessThan(50);
      expect(playback.getBufferedMs()).toBe(0);
      expect(
        playback.enqueuePcm16({ pcmBytes: pcm, sampleRate: 24000, responseId: respId, generationId: gen })
      ).toBe(false);
    }

    // New valid turn after rapid interruptions succeeds cleanly
    const freshAccepted = playback.enqueuePcm16({
      pcmBytes: pcm,
      sampleRate: 24000,
      responseId: 'resp_fresh',
      generationId: engine.getGenerationId(),
    });
    expect(freshAccepted).toBe(true);
  });

  it('accepts generation IDs from a new session without reviving cancelled responses', () => {
    const playback = new AudioPlaybackManager();
    playback.advanceGenerationFloor(5);
    playback.stopAllImmediate({ responseId: 'old-response' });

    playback.resetSession();

    expect(playback.isResponseCancelled('old-response', 1)).toBe(true);
    expect(playback.isResponseCancelled('new-response', 1)).toBe(false);
  });
});
