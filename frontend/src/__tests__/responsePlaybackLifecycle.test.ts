import { afterEach, describe, expect, it, vi } from 'vitest';
import { AudioPlaybackManager } from '../audio/AudioPlayback';
import { LocalTTSManager } from '../audio/LocalTTS';
import { InterruptionEngine } from '../engines/InterruptionEngine';
import { ResponsePlaybackTracker } from '../engines/ResponsePlaybackTracker';
import { TypedTurnSubmissionQueue } from '../engines/TypedTurnSubmissionQueue';

class MockUtterance {
  public lang = '';
  public voice: SpeechSynthesisVoice | null = null;
  public rate = 1;
  public onend: ((event: SpeechSynthesisEvent) => void) | null = null;
  public onerror: ((event: SpeechSynthesisErrorEvent) => void) | null = null;

  constructor(public readonly text: string) {}
}

class MockWorker {
  public onmessage: ((event: MessageEvent) => void) | null = null;
  public onerror: ((event: ErrorEvent) => void) | null = null;

  public postMessage(message: { type: string; jobId?: string; text?: string }): void {
    if (message.type === 'preload') {
      this.onmessage?.({
        data: { type: 'status', status: 'ready' },
      } as MessageEvent);
    } else if (message.type === 'synthesize') {
      this.onmessage?.({
        data: {
          type: 'audio',
          jobId: message.jobId,
          responseId: 'resp',
          generationId: 1,
          samples: new Float32Array([0.1]),
          sampleRate: 24000,
        },
      } as MessageEvent);
    }
  }

  public terminate(): void {}
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('response playback lifecycle', () => {
  it('commits only completed chunks and prevents duplicate commits', () => {
    const tracker = new ResponsePlaybackTracker();
    tracker.setGeneratedText('resp', 1, 'First sentence. Second sentence.');
    tracker.recordPlayedChunk('resp', 1, 'First sentence.');

    expect(tracker.markGenerationComplete('resp', 1, 'First sentence. Second sentence.')).toBeNull();
    expect(tracker.markPlaybackComplete('resp', 1)).toMatchObject({
      playedText: 'First sentence.',
      shouldCommit: true,
    });
    expect(tracker.markPlaybackComplete('resp', 1)).toBeNull();
  });

  it('does not commit when playback finishes before generation, then commits once generation completes', () => {
    const tracker = new ResponsePlaybackTracker();
    tracker.recordPlayedChunk('resp', 1, 'Completed speech.');
    expect(tracker.markPlaybackComplete('resp', 1)).toBeNull();
    expect(tracker.markGenerationComplete('resp', 1, 'Completed speech. Queued text.')).toMatchObject({
      playedText: 'Completed speech.',
      shouldCommit: true,
    });
    expect(tracker.markGenerationComplete('resp', 1, 'Completed speech. Queued text.')).toBeNull();
  });

  it('keeps only completed text when interrupted and ignores a late playback completion', () => {
    const tracker = new ResponsePlaybackTracker();
    tracker.setGeneratedText('resp', 1, 'Played. Queued and cancelled.');
    tracker.recordPlayedChunk('resp', 1, 'Played.');

    expect(tracker.markInterrupted('resp', 1)).toMatchObject({
      playedText: 'Played.',
      shouldCommit: true,
    });
    expect(tracker.markPlaybackComplete('resp', 1)).toBeNull();
  });

  it('waits for browser speech onend before confirming playback and cancels stale utterances', async () => {
    const utterances: MockUtterance[] = [];
    const speechSynthesis = {
      cancel: vi.fn(),
      getVoices: () => [{ name: 'English', lang: 'en-US' }] as SpeechSynthesisVoice[],
      speak: vi.fn((utterance: MockUtterance) => utterances.push(utterance)),
      speaking: false,
    };
    vi.stubGlobal('SpeechSynthesisUtterance', MockUtterance);
    vi.stubGlobal('speechSynthesis', speechSynthesis);

    const playback = new AudioPlaybackManager();
    const tts = new LocalTTSManager(playback);
    const interruption = new InterruptionEngine(playback, tts);
    const typedQueue = new TypedTurnSubmissionQueue();
    const played: string[] = [];
    const completed = vi.fn();
    tts.onChunkPlaybackComplete((event) => played.push(event.text));
    tts.onResponsePlaybackComplete(completed);

    tts.speakChunk({
      text: 'Old answer.',
      language: 'en',
      responseId: 'resp',
      generationId: 1,
    });
    tts.markResponseGenerationComplete('resp', 1);
    await vi.waitFor(() => expect(utterances).toHaveLength(1));
    expect(played).toEqual([]);
    expect(completed).not.toHaveBeenCalled();

    expect(typedQueue.submit('Next typed question?', true)).toEqual({ type: 'interrupt' });
    interruption.executeImmediateCancel('resp');
    expect(typedQueue.acknowledgeInterrupt()).toBe('Next typed question?');
    expect(speechSynthesis.cancel).toHaveBeenCalledOnce();
    utterances[0].onend?.(new Event('end') as SpeechSynthesisEvent);
    await Promise.resolve();

    expect(played).toEqual([]);
    expect(completed).not.toHaveBeenCalled();
    tts.dispose();
  });

  it('resets TTS generation floor for a new session while rejecting old responses', async () => {
    const utterances: MockUtterance[] = [];
    vi.stubGlobal('SpeechSynthesisUtterance', MockUtterance);
    vi.stubGlobal('speechSynthesis', {
      cancel: vi.fn(),
      getVoices: () => [{ name: 'Hindi', lang: 'hi-IN' }] as SpeechSynthesisVoice[],
      speak: vi.fn((utterance: MockUtterance) => utterances.push(utterance)),
      speaking: false,
    });

    const tts = new LocalTTSManager(new AudioPlaybackManager());
    tts.speakChunk({
      text: 'Old response.',
      language: 'hi',
      responseId: 'old-response',
      generationId: 1,
    });
    tts.cancelAll();
    tts.resetSession();
    tts.speakChunk({
      text: 'New response.',
      language: 'hi',
      responseId: 'new-response',
      generationId: 1,
    });

    await vi.waitFor(() => expect(utterances).toHaveLength(1));
    expect(utterances[0].text).toBe('New response.');
    tts.dispose();
  });

  it('waits for Kokoro audio completion before switching to browser speech', async () => {
    vi.stubGlobal('Worker', MockWorker);
    vi.stubGlobal('SpeechSynthesisUtterance', MockUtterance);
    const utterances: MockUtterance[] = [];
    vi.stubGlobal('speechSynthesis', {
      cancel: vi.fn(),
      getVoices: () => [
        { name: 'English', lang: 'en-US' },
        { name: 'Hindi', lang: 'hi-IN' },
      ] as SpeechSynthesisVoice[],
      speak: vi.fn((utterance: MockUtterance) => utterances.push(utterance)),
      speaking: false,
    });

    const playback = new AudioPlaybackManager();
    let finishKokoroPlayback: (() => void) | undefined;
    vi.spyOn(playback, 'enqueueFloat32').mockImplementation((_params, options) => {
      finishKokoroPlayback = options?.onPlaybackComplete;
      return true;
    });
    const tts = new LocalTTSManager(playback);
    const completed = vi.fn();
    tts.onResponsePlaybackComplete(completed);

    tts.speakChunk({
      text: 'Kokoro first.',
      language: 'en',
      responseId: 'resp',
      generationId: 1,
    });
    tts.speakChunk({
      text: 'Hindi next.',
      language: 'hi',
      responseId: 'resp',
      generationId: 1,
    });
    tts.markResponseGenerationComplete('resp', 1);

    await vi.waitFor(() => expect(finishKokoroPlayback).toBeTypeOf('function'));
    expect(utterances).toHaveLength(0);
    expect(completed).not.toHaveBeenCalled();

    finishKokoroPlayback?.();
    await vi.waitFor(() => expect(utterances).toHaveLength(1));
    expect(completed).not.toHaveBeenCalled();

    utterances[0].onend?.(new Event('end') as SpeechSynthesisEvent);
    await vi.waitFor(() => expect(completed).toHaveBeenCalledOnce());
    tts.dispose();
  });

  it('confirms native audio playback only after AudioBufferSourceNode.onended', async () => {
    const source = {
      buffer: null,
      connect: vi.fn(),
      disconnect: vi.fn(),
      start: vi.fn(),
      stop: vi.fn(),
      onended: null as (() => void) | null,
    };
    const context = {
      currentTime: 1,
      state: 'running',
      resume: vi.fn().mockResolvedValue(undefined),
      close: vi.fn().mockResolvedValue(undefined),
      createGain: () => ({
        gain: {
          setValueAtTime: vi.fn(),
          cancelScheduledValues: vi.fn(),
        },
        connect: vi.fn(),
      }),
      createAnalyser: () => ({
        fftSize: 512,
        connect: vi.fn(),
        getFloatTimeDomainData: vi.fn(),
      }),
      createBuffer: (_channels: number, length: number) => ({
        duration: length / 24000,
        getChannelData: () => new Float32Array(length),
      }),
      createBufferSource: () => source,
      destination: {},
    };
    vi.stubGlobal('AudioContext', vi.fn(() => context));

    const playback = new AudioPlaybackManager();
    await playback.ensureContext();
    const onComplete = vi.fn();
    playback.onResponsePlaybackComplete(onComplete);
    expect(
      playback.enqueuePcm16({
        pcmBytes: new Uint8Array(4),
        sampleRate: 24000,
        responseId: 'native',
        generationId: 2,
      })
    ).toBe(true);
    playback.markResponseGenerationComplete('native', 2);

    expect(onComplete).not.toHaveBeenCalled();
    source.onended?.();
    expect(onComplete).toHaveBeenCalledWith({
      responseId: 'native',
      generationId: 2,
      playedAudio: true,
    });
  });

  it('defers typed turns until interruption acknowledgement and keeps only the latest', () => {
    const queue = new TypedTurnSubmissionQueue();
    expect(queue.submit('first typed question', true)).toEqual({ type: 'interrupt' });
    expect(queue.isAwaitingInterruptAck()).toBe(true);
    expect(queue.isInterruptRequestStarted()).toBe(false);
    queue.noteInterruptStarted();
    expect(queue.isInterruptRequestStarted()).toBe(true);
    expect(queue.submit('replacement question', true)).toEqual({ type: 'queued' });
    expect(queue.acknowledgeInterrupt()).toBe('replacement question');
    expect(queue.acknowledgeInterrupt()).toBeNull();
  });

  it('clears a timed-out interrupt wait so a failed acknowledgement cannot strand the queue', () => {
    vi.useFakeTimers();
    const queue = new TypedTurnSubmissionQueue();
    const onTimeout = vi.fn(() => queue.clear());
    expect(queue.submit('question awaiting interruption', true)).toEqual({ type: 'interrupt' });
    queue.startInterruptAckTimeout(1_000, onTimeout);

    vi.advanceTimersByTime(999);
    expect(onTimeout).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);

    expect(onTimeout).toHaveBeenCalledOnce();
    expect(queue.isAwaitingInterruptAck()).toBe(false);
    expect(queue.submit('question after recovery', false)).toEqual({
      type: 'send',
      text: 'question after recovery',
    });
  });

  it('cancels the acknowledgement timeout when the ack arrives', () => {
    vi.useFakeTimers();
    const queue = new TypedTurnSubmissionQueue();
    const onTimeout = vi.fn();
    queue.submit('question', true);
    queue.startInterruptAckTimeout(1_000, onTimeout);

    expect(queue.acknowledgeInterrupt()).toBe('question');
    vi.advanceTimersByTime(1_000);
    expect(onTimeout).not.toHaveBeenCalled();
  });
});
