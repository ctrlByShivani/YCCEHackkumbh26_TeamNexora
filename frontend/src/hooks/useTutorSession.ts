import { useCallback, useEffect, useRef, useState } from 'react';
import { AudioCaptureManager } from '../audio/AudioCapture';
import { AudioPlaybackManager } from '../audio/AudioPlayback';
import { LocalTTSManager } from '../audio/LocalTTS';
import { LocalSpeechToText } from '../audio/LocalSpeechToText';
import { SpeakerVerificationManager } from '../audio/SpeakerVerification';
import { VoiceActivityDetector, type VadFrameResult } from '../audio/VoiceActivityDetector';
import { ConversationStateMachine } from '../engines/ConversationState';
import { AdaptiveEndpointDetector } from '../engines/EndpointDetector';
import { InterruptionEngine } from '../engines/InterruptionEngine';
import { ResponsePlaybackTracker, type ResponsePlaybackCommit } from '../engines/ResponsePlaybackTracker';
import { TypedTurnSubmissionQueue } from '../engines/TypedTurnSubmissionQueue';
import { usesLocalTts } from '../utils/providerDisplay';
import { TutorWebSocketClient, type ServerControlEvent } from '../services/TutorClient';
import type {
  DiagnosticsSnapshot,
  LatencyPercentileStats,
  ProviderId,
  SessionSettings,
  TranscriptEntry,
  TutorState,
} from '../types/tutor';

const DEFAULT_SETTINGS: SessionSettings = {
  language: 'auto',
  level: 'general',
  subject: '',
  providerMode: 'ollama-only',
  noiseCancellation: true,
  noiseStrength: 'standard',
  autoGainControl: true,
  voiceLockEnabled: false,
  voiceLockThreshold: 0.58,
  speechSpeed: 1.0,
  theme: 'dark',
};

function computePercentiles(samples: number[]): LatencyPercentileStats {
  if (samples.length === 0) {
    return { count: 0, lastMs: null, p50Ms: null, p95Ms: null, maxMs: null };
  }
  const sorted = [...samples].sort((a, b) => a - b);
  const pick = (p: number) => sorted[Math.min(sorted.length - 1, Math.floor(p * (sorted.length - 1)))];
  return {
    count: samples.length,
    lastMs: samples[samples.length - 1],
    p50Ms: Math.round(pick(0.5)),
    p95Ms: Math.round(pick(0.95)),
    maxMs: Math.round(sorted[sorted.length - 1]),
  };
}

function pcm16ChunksToFloat32(chunks: Int16Array[]): Float32Array {
  const sampleCount = chunks.reduce((total, chunk) => total + chunk.length, 0);
  const samples = new Float32Array(sampleCount);
  let offset = 0;
  for (const chunk of chunks) {
    for (let index = 0; index < chunk.length; index += 1) {
      samples[offset + index] = chunk[index]! / 32768;
    }
    offset += chunk.length;
  }
  return samples;
}

function mergeFloat32Chunks(chunks: Float32Array[]): Float32Array {
  const sampleCount = chunks.reduce((total, chunk) => total + chunk.length, 0);
  const samples = new Float32Array(sampleCount);
  let offset = 0;
  for (const chunk of chunks) {
    samples.set(chunk, offset);
    offset += chunk.length;
  }
  return samples;
}

export function useTutorSession() {
  const [settings, setSettings] = useState<SessionSettings>(DEFAULT_SETTINGS);
  const [state, setState] = useState<TutorState>('IDLE');
  const [transcript, setTranscript] = useState<TranscriptEntry[]>([]);
  const [isSessionActive, setIsSessionActive] = useState(false);
  const [isMuted, setIsMuted] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [voiceLockEnrolling, setVoiceLockEnrolling] = useState(false);
  const [voiceLockProfileMeta, setVoiceLockProfileMeta] = useState<{
    enrolled: boolean;
    enrolledAtIso?: string;
    sampleSeconds?: number;
  }>({ enrolled: false });

  const [diagnostics, setDiagnostics] = useState<DiagnosticsSnapshot>({
    activeProvider: null,
    activeModel: '',
    wsStatus: 'disconnected',
    rttMs: null,
    vadProbability: 0,
    micRms: 0,
    outputRms: 0,
    noiseFloor: 0.005,
    gateOpen: false,
    playbackBufferMs: 0,
    sttLatencyMs: null,
    sttProvider: null,
    sttModel: null,
    ttftMs: null,
    firstAudioLatencyMs: null,
    eouToFirstAudioMs: null,
    interruptionLatencyMs: null,
    localCancellationMs: null,
    interruptionStats: computePercentiles([]),
    firstAudioStats: computePercentiles([]),
    eouStats: computePercentiles([]),
    audioChunksDiscarded: 0,
    providerErrors: [],
    quota: null,
    appliedAudioSettings: null,
    voiceLockStatus: 'disabled',
    voiceLockSimilarity: null,
    ttsEngine: 'Gemini Native Audio',
    ttsNotice: null,
  });

  // Persistent engine refs
  const stateMachineRef = useRef(new ConversationStateMachine());
  const wsRef = useRef(new TutorWebSocketClient());
  const captureRef = useRef(new AudioCaptureManager());
  const playbackRef = useRef(new AudioPlaybackManager());
  const vadRef = useRef(new VoiceActivityDetector());
  const endpointRef = useRef(new AdaptiveEndpointDetector());
  const localTtsRef = useRef<LocalTTSManager | null>(null);
  const localSttRef = useRef(new LocalSpeechToText());
  const interruptionRef = useRef<InterruptionEngine | null>(null);
  const voiceLockRef = useRef(new SpeakerVerificationManager());
  const responsePlaybackTrackerRef = useRef(new ResponsePlaybackTracker());
  const typedTurnQueueRef = useRef(new TypedTurnSubmissionQueue());

  // Mutable live tracking refs for zero-stale closures in audio callbacks
  const settingsRef = useRef(settings);
  settingsRef.current = settings;
  const activeResponseIdRef = useRef<string | null>(null);
  const activeResponseGenerationIdRef = useRef<number | null>(null);
  const activeProviderRef = useRef<ProviderId | null>(null);
  const activeTutorTextRef = useRef<string>('');
  const activeStudentEntryIdRef = useRef<string | null>(null);
  const activeTutorEntryIdRef = useRef<string | null>(null);
  const clientEouStartedMsRef = useRef<number | null>(null);
  const firstChunkMeasuredForTurnRef = useRef(false);
  const isMutedRef = useRef(false);
  isMutedRef.current = isMuted;
  const sessionActiveRef = useRef(false);
  sessionActiveRef.current = isSessionActive;

  // Voice lock buffering refs
  const voiceLockEnrollingRef = useRef(false);
  const enrollmentSamplesRef = useRef<Float32Array[]>([]);
  const utteranceSamplesRef = useRef<Float32Array[]>([]);
  const utteranceVerifiedRef = useRef<boolean | null>(null);
  const utteranceVerifyingRef = useRef(false);

  // Real measured latency arrays
  const interruptionSamplesRef = useRef<number[]>([]);
  const firstAudioSamplesRef = useRef<number[]>([]);
  const eouSamplesRef = useRef<number[]>([]);
  const liveMetersRef = useRef({
    vadProbability: 0,
    micRms: 0,
    noiseFloor: 0.005,
    gateOpen: false,
  });

  if (!localTtsRef.current) {
    localTtsRef.current = new LocalTTSManager(playbackRef.current);
  }
  if (!interruptionRef.current) {
    interruptionRef.current = new InterruptionEngine(playbackRef.current, localTtsRef.current);
  }

  // Initialize saved Voice Lock profile status once
  useEffect(() => {
    const profile = voiceLockRef.current.getProfile();
    setVoiceLockProfileMeta({
      enrolled: Boolean(profile),
      enrolledAtIso: profile?.enrolledAtIso,
      sampleSeconds: profile?.sampleSeconds,
    });
  }, []);

  // Sync state machine updates to React state
  useEffect(() => {
    return stateMachineRef.current.onChange((next) => {
      setState(next);
    });
  }, []);

  // Subscribe to playback & LocalTTS state transitions (SPEAKING <-> LISTENING)
  useEffect(() => {
    const syncSpeakingState = () => {
      if (!sessionActiveRef.current) return;
      const anyPlaying =
        playbackRef.current.isPlaying() || Boolean(localTtsRef.current?.isSpeaking());
      const cur = stateMachineRef.current.getState();
      if (anyPlaying) {
        stateMachineRef.current.transition('SPEAKING');
      } else if (cur === 'SPEAKING') {
        stateMachineRef.current.transition(isMutedRef.current ? 'MUTED' : 'LISTENING');
      }
    };

    const unsubPlayback = playbackRef.current.onPlaybackStateChange(syncSpeakingState);
    const unsubLocalSpeaking = localTtsRef.current?.onSpeakingChange(syncSpeakingState);

    const unsubTts = localTtsRef.current?.onStatusChange((info) => {
      setDiagnostics((prev) => ({
        ...prev,
        ttsEngine: info.engine,
        ttsNotice: info.notice,
      }));
    });

    return () => {
      unsubPlayback();
      unsubLocalSpeaking?.();
      unsubTts?.();
    };
  }, []);

  // Periodic light meter polling for UI (~16 fps) decoupled from audio processing
  useEffect(() => {
    if (!isSessionActive) return;
    const timer = window.setInterval(() => {
      const m = liveMetersRef.current;
      setDiagnostics((prev) => ({
        ...prev,
        vadProbability: Number(m.vadProbability.toFixed(3)),
        micRms: Number(m.micRms.toFixed(4)),
        outputRms: Number(playbackRef.current.getOutputRms().toFixed(4)),
        noiseFloor: Number(m.noiseFloor.toFixed(4)),
        gateOpen: m.gateOpen,
        playbackBufferMs: playbackRef.current.getBufferedMs(),
        audioChunksDiscarded: playbackRef.current.getDiscardedCount(),
      }));
    }, 60);
    return () => clearInterval(timer);
  }, [isSessionActive]);

  const upsertTranscript = useCallback(
    (entry: Omit<TranscriptEntry, 'timestampMs'> & { timestampMs?: number }) => {
      setTranscript((prev) => {
        const idx = prev.findIndex((t) => t.id === entry.id);
        const item: TranscriptEntry = {
          ...entry,
          timestampMs: entry.timestampMs ?? Date.now(),
        };
        if (idx >= 0) {
          const copy = [...prev];
          copy[idx] = { ...copy[idx], ...item };
          return copy;
        }
        return [...prev.slice(-100), item];
      });
    },
    []
  );

  const sendPlaybackCommit = useCallback((result: ResponsePlaybackCommit | null) => {
    if (!result?.shouldCommit) return;
    wsRef.current.sendJson({
      type: 'playback_commit',
      responseId: result.responseId,
      playedText: result.playedText,
      fullGeneratedText: result.fullGeneratedText,
      wasInterrupted: false,
    });
  }, []);

  const clearActiveResponse = useCallback((responseId: string, generationId: number) => {
    if (
      activeResponseIdRef.current !== responseId ||
      activeResponseGenerationIdRef.current !== generationId
    ) {
      return;
    }
    activeResponseIdRef.current = null;
    activeResponseGenerationIdRef.current = null;
    activeTutorEntryIdRef.current = null;
    activeTutorTextRef.current = '';
    if (!playbackRef.current.isPlaying() && !localTtsRef.current?.isSpeaking()) {
      stateMachineRef.current.transition(isMutedRef.current ? 'MUTED' : 'LISTENING');
    }
  }, []);

  const dispatchTextTurn = useCallback((text: string) => {
    clientEouStartedMsRef.current = performance.now();
    firstChunkMeasuredForTurnRef.current = false;
    stateMachineRef.current.transition('PROCESSING');
    wsRef.current.sendJson({ type: 'text_turn', text });
  }, []);

  const failPendingInterrupt = useCallback((message: string) => {
    if (!typedTurnQueueRef.current.isAwaitingInterruptAck()) return;

    typedTurnQueueRef.current.clear();
    playbackRef.current.stopAllImmediate({ responseId: activeResponseIdRef.current });
    localTtsRef.current?.cancelAll();
    responsePlaybackTrackerRef.current.clear();
    activeResponseIdRef.current = null;
    activeResponseGenerationIdRef.current = null;
    activeTutorEntryIdRef.current = null;
    activeTutorTextRef.current = '';
    sessionActiveRef.current = false;
    setIsSessionActive(false);
    stateMachineRef.current.forceReset();
    setErrorMessage(message);
    wsRef.current.disconnect();
    void captureRef.current.stop().catch((err) => {
      setErrorMessage(
        `${message} Audio capture cleanup failed: ${err instanceof Error ? err.message : String(err)}`
      );
    });
  }, []);

  useEffect(() => {
    const unsubscribeChunk = localTtsRef.current?.onChunkPlaybackComplete((event) => {
      responsePlaybackTrackerRef.current.recordPlayedChunk(
        event.responseId,
        event.generationId,
        event.text
      );
    });
    const unsubscribeLocalTts = localTtsRef.current?.onResponsePlaybackComplete((event) => {
      const result = responsePlaybackTrackerRef.current.markPlaybackComplete(
        event.responseId,
        event.generationId
      );
      sendPlaybackCommit(result);
      clearActiveResponse(event.responseId, event.generationId);
    });
    const unsubscribeAudio = playbackRef.current.onResponsePlaybackComplete((event) => {
      const result = responsePlaybackTrackerRef.current.markPlaybackComplete(
        event.responseId,
        event.generationId,
        event.playedAudio
      );
      sendPlaybackCommit(result);
      clearActiveResponse(event.responseId, event.generationId);
    });

    return () => {
      unsubscribeChunk?.();
      unsubscribeLocalTts?.();
      unsubscribeAudio();
    };
  }, [clearActiveResponse, sendPlaybackCommit]);

  const triggerInterruption = useCallback(
    (reason: 'vad_barge_in' | 'manual' | 'voice_lock_reject', onsetMs?: number) => {
      const engine = interruptionRef.current;
      if (!engine) return;

      const respId = activeResponseIdRef.current;
      const generationId = activeResponseGenerationIdRef.current;
      const interrupted = respId && generationId !== null
        ? responsePlaybackTrackerRef.current.markInterrupted(respId, generationId)
        : null;
      const playedText = interrupted?.playedText ?? '';
      const tutorEntryId = activeTutorEntryIdRef.current;
      const interruptAlreadyPending = typedTurnQueueRef.current.isInterruptRequestStarted();

      const result = engine.executeImmediateCancel(respId, onsetMs ?? performance.now());

      if (tutorEntryId) {
        setTranscript((prev) =>
          prev.map((item) =>
            item.id === tutorEntryId ? { ...item, isFinal: true, interrupted: true } : item
          )
        );
      }

      activeResponseIdRef.current = null;
      activeResponseGenerationIdRef.current = null;
      activeTutorTextRef.current = '';
      activeTutorEntryIdRef.current = null;
      firstChunkMeasuredForTurnRef.current = false;

      if (reason !== 'voice_lock_reject') {
        stateMachineRef.current.transition('INTERRUPTED');
        stateMachineRef.current.transition(isMutedRef.current ? 'MUTED' : 'LISTENING');
      }

      if (reason !== 'voice_lock_reject') {
        interruptionSamplesRef.current.push(result.endToEndLatencyMs);
        if (interruptionSamplesRef.current.length > 50) {
          interruptionSamplesRef.current.shift();
        }
        setDiagnostics((prev) => ({
          ...prev,
          interruptionLatencyMs: result.endToEndLatencyMs,
          localCancellationMs: result.localCancellationMs,
          interruptionStats: computePercentiles(interruptionSamplesRef.current),
          audioChunksDiscarded: playbackRef.current.getDiscardedCount(),
        }));
      }

      if (!interruptAlreadyPending) {
        typedTurnQueueRef.current.noteInterruptStarted();
        wsRef.current.sendJson({
          type: 'interrupt',
          responseId: respId ?? '',
          reason,
          playedText,
        });
        typedTurnQueueRef.current.startInterruptAckTimeout(10_000, () => {
          failPendingInterrupt(
            'The interruption was not acknowledged. The session was closed safely; please submit your question again.'
          );
        });
      }
    },
    [failPendingInterrupt]
  );

  const handleServerEvent = useCallback(
    (event: ServerControlEvent) => {
      switch (event.type) {
        case 'session_created': {
          setDiagnostics((prev) => ({ ...prev, quota: event.quota }));
          break;
        }

        case 'provider_ready': {
          setErrorMessage(null);
          activeProviderRef.current = event.provider;
          const nextState = isMutedRef.current ? 'MUTED' : 'LISTENING';
          stateMachineRef.current.transition(nextState);
          if (usesLocalTts(event.provider)) {
            localTtsRef.current?.preloadKokoro();
          }
          setDiagnostics((prev) => ({
            ...prev,
            activeProvider: event.provider,
            activeModel: event.model,
            quota: event.quota ?? prev.quota,
            ttsEngine:
              event.provider === 'gemini'
                ? 'Gemini Native Audio (24kHz PCM)'
                : localTtsRef.current?.getStatus().engine ?? 'Local / Browser TTS',
          }));
          break;
        }

        case 'state': {
          if (event.state === 'reconnecting') {
            stateMachineRef.current.transition('RECONNECTING');
          }
          break;
        }

        case 'provider_switched': {
          activeProviderRef.current = event.to;
          stateMachineRef.current.transition('SWITCHING_PROVIDER');
          interruptionRef.current?.executeImmediateCancel(activeResponseIdRef.current);
          activeResponseIdRef.current = null;
          activeResponseGenerationIdRef.current = null;
          activeTutorEntryIdRef.current = null;
          activeTutorTextRef.current = '';
          if (usesLocalTts(event.to)) {
            localTtsRef.current?.preloadKokoro();
          }
          upsertTranscript({
            id: `sys_switch_${Date.now()}`,
            role: 'system',
            text: `Switched AI engine from ${event.from.toUpperCase()} to ${event.to.toUpperCase()} (${event.model}). Reason: ${event.reason}`,
            isFinal: true,
          });
          setDiagnostics((prev) => ({
            ...prev,
            activeProvider: event.to,
            activeModel: event.model,
          }));
          stateMachineRef.current.transition(isMutedRef.current ? 'MUTED' : 'LISTENING');
          break;
        }

        case 'transcript': {
          if (event.role === 'student') {
            endpointRef.current.setInterimTranscript(event.text);
            const entryId = activeStudentEntryIdRef.current ?? `stu_${Date.now()}`;
            activeStudentEntryIdRef.current = entryId;
            upsertTranscript({
              id: entryId,
              role: 'student',
              text: event.text,
              isFinal: event.isFinal,
            });
            if (event.isFinal) {
              activeStudentEntryIdRef.current = null;
            }
          } else {
            const respId = event.responseId ?? activeResponseIdRef.current ?? `tut_${Date.now()}`;
            if (playbackRef.current.isResponseCancelled(respId, event.generationId)) {
              return;
            }
            if (activeResponseIdRef.current !== respId) {
              activeTutorTextRef.current = '';
              activeTutorEntryIdRef.current = null;
            }
            activeResponseIdRef.current = respId;
            activeResponseGenerationIdRef.current = event.generationId;
            activeTutorTextRef.current = event.text;
            responsePlaybackTrackerRef.current.setGeneratedText(
              respId,
              event.generationId,
              event.text
            );
            const entryId = activeTutorEntryIdRef.current ?? `tut_entry_${respId}`;
            activeTutorEntryIdRef.current = entryId;
            upsertTranscript({
              id: entryId,
              role: 'tutor',
              text: event.text,
              isFinal: event.isFinal,
              interrupted: event.interrupted,
              provider: activeProviderRef.current ?? undefined,
            });
          }
          break;
        }

        case 'tts_chunk': {
          if (playbackRef.current.isResponseCancelled(event.responseId, event.generationId)) {
            return;
          }
          if (activeResponseIdRef.current !== event.responseId) {
            activeTutorTextRef.current = '';
            activeTutorEntryIdRef.current = null;
          }
          activeResponseIdRef.current = event.responseId;
          activeResponseGenerationIdRef.current = event.generationId;
          stateMachineRef.current.transition('SPEAKING');

          if (!firstChunkMeasuredForTurnRef.current && clientEouStartedMsRef.current !== null) {
            firstChunkMeasuredForTurnRef.current = true;
            const eouMs = Math.round(performance.now() - clientEouStartedMsRef.current);
            eouSamplesRef.current.push(eouMs);
            firstAudioSamplesRef.current.push(eouMs);
            setDiagnostics((prev) => ({
              ...prev,
              firstAudioLatencyMs: eouMs,
              eouToFirstAudioMs: eouMs,
              firstAudioStats: computePercentiles(firstAudioSamplesRef.current),
              eouStats: computePercentiles(eouSamplesRef.current),
            }));
          }

          localTtsRef.current?.speakChunk({
            text: event.text,
            language: event.language,
            responseId: event.responseId,
            generationId: event.generationId,
            speed: settingsRef.current.speechSpeed,
          });
          break;
        }

        case 'turn_complete': {
          const isActiveResponse =
            activeResponseIdRef.current === event.responseId &&
            activeResponseGenerationIdRef.current === event.generationId;
          if (isActiveResponse && activeTutorEntryIdRef.current) {
            const entryId = activeTutorEntryIdRef.current;
            setTranscript((prev) =>
              prev.map((t) =>
                t.id === entryId ? { ...t, isFinal: true, interrupted: event.interrupted } : t
              )
            );
          }

          if (event.interrupted) {
            responsePlaybackTrackerRef.current.markInterrupted(
              event.responseId,
              event.generationId
            );
          } else {
            const result = responsePlaybackTrackerRef.current.markGenerationComplete(
              event.responseId,
              event.generationId,
              isActiveResponse ? activeTutorTextRef.current : ''
            );
            sendPlaybackCommit(result);
            if (event.provider === 'gemini') {
              playbackRef.current.markResponseGenerationComplete(
                event.responseId,
                event.generationId
              );
            } else {
              localTtsRef.current?.markResponseGenerationComplete(
                event.responseId,
                event.generationId
              );
            }
          }

          if (isActiveResponse) firstChunkMeasuredForTurnRef.current = false;

          if (!playbackRef.current.isPlaying() && !localTtsRef.current?.isSpeaking()) {
            stateMachineRef.current.transition(isMutedRef.current ? 'MUTED' : 'LISTENING');
          }
          break;
        }

        case 'provider_interrupted': {
          if (event.responseId && event.responseId !== activeResponseIdRef.current) {
            break;
          }
          if (event.responseId) {
            responsePlaybackTrackerRef.current.markInterrupted(
              event.responseId,
              event.generationId
            );
          }
          playbackRef.current.stopAllImmediate({ responseId: event.responseId });
          localTtsRef.current?.cancelAll();
          if (activeTutorEntryIdRef.current) {
            const entryId = activeTutorEntryIdRef.current;
            setTranscript((prev) =>
              prev.map((t) =>
                t.id === entryId ? { ...t, isFinal: true, interrupted: true } : t
              )
            );
          }
          activeResponseIdRef.current = null;
          activeResponseGenerationIdRef.current = null;
          activeTutorEntryIdRef.current = null;
          activeTutorTextRef.current = '';
          break;
        }

        case 'interrupt_ack': {
          playbackRef.current.advanceGenerationFloor(event.providerGenerationId);
          const queuedText = typedTurnQueueRef.current.acknowledgeInterrupt();
          if (queuedText) dispatchTextTurn(queuedText);
          break;
        }

        case 'tool_activity': {
          upsertTranscript({
            id: `tool_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
            role: 'system',
            text: `Verified via ${event.toolName}: ${event.inputSummary} -> ${event.outputSummary}`,
            isFinal: true,
            toolNote: event.grounded ? 'Grounded' : 'Advisory',
          });
          break;
        }

        case 'metrics': {
          setDiagnostics((prev) => {
            const hasSttMetric = event.sttLatencyMs !== undefined;
            return {
              ...prev,
              ...(hasSttMetric
                ? { sttProvider: event.provider, sttModel: event.model }
                : {}),
              sttLatencyMs: event.sttLatencyMs ?? prev.sttLatencyMs,
              ttftMs: event.ttftMs ?? prev.ttftMs,
              quota: event.quota ?? prev.quota,
            };
          });
          break;
        }

        case 'pong': {
          const rtt = Math.max(0, Math.round(performance.now() - event.clientTs));
          setDiagnostics((prev) => ({ ...prev, rttMs: rtt }));
          break;
        }

        case 'provider_error': {
          failPendingInterrupt(event.classified.message);
          setDiagnostics((prev) => ({
            ...prev,
            providerErrors: [...prev.providerErrors.slice(-9), `${event.provider}: ${event.classified.message}`],
            quota: event.quota ?? prev.quota,
          }));
          if (event.classified.category === 'rate_limited' && !event.recoverable) {
            stateMachineRef.current.transition('RATE_LIMITED');
          }
          break;
        }

        case 'all_providers_exhausted': {
          failPendingInterrupt(event.message);
          setErrorMessage(event.message);
          stateMachineRef.current.transition('RATE_LIMITED');
          setDiagnostics((prev) => ({
            ...prev,
            providerErrors: [...prev.providerErrors.slice(-9), event.message],
          }));
          break;
        }

        case 'conversation_reset': {
          setTranscript([]);
          activeResponseIdRef.current = null;
          activeTutorEntryIdRef.current = null;
          activeStudentEntryIdRef.current = null;
          activeTutorTextRef.current = '';
          break;
        }

        case 'session_limit_reached':
        case 'error': {
          failPendingInterrupt(event.message);
          setErrorMessage(event.message);
          setDiagnostics((prev) => ({
            ...prev,
            providerErrors: [...prev.providerErrors.slice(-9), event.message],
            quota: 'quota' in event && event.quota ? event.quota : prev.quota,
          }));
          if (event.type === 'session_limit_reached' || event.code === 'PROVIDER_CONNECT_FAILED') {
            stateMachineRef.current.transition('ERROR');
          }
          break;
        }
      }
    },
    [
      clearActiveResponse,
      dispatchTextTurn,
      failPendingInterrupt,
      sendPlaybackCommit,
      upsertTranscript,
    ]
  );

  const handleVadFrame = useCallback(
    (res: VadFrameResult) => {
      liveMetersRef.current = {
        vadProbability: res.speechProbability,
        micRms: res.gatedRms,
        noiseFloor: res.noiseFloor,
        gateOpen: res.gateOpen,
      };

      // Handle Voice Lock enrollment recording separately when active
      if (voiceLockEnrollingRef.current) {
        if (res.isSpeechFrame || res.speechProbability >= 0.4) {
          enrollmentSamplesRef.current.push(res.frameFloat32);
        }
        return;
      }

      if (!sessionActiveRef.current || isMutedRef.current) return;

      const curState = stateMachineRef.current.getState();
      const isTutorOutputActive =
        curState === 'SPEAKING' ||
        playbackRef.current.isPlaying() ||
        Boolean(localTtsRef.current?.isSpeaking()) ||
        Boolean(activeResponseIdRef.current);

      // 1. Sub-500ms client-side interruption detection during tutor output
      if (isTutorOutputActive) {
        const bargeIn = interruptionRef.current?.evaluateDuringTutorOutput({
          speechProbability: res.speechProbability,
          gateOpen: res.gateOpen,
          capturedAtMs: res.capturedAtMs,
          activeResponseId: activeResponseIdRef.current,
          isTutorOutputActive,
        });

        if (bargeIn?.triggered) {
          triggerInterruption('vad_barge_in', res.capturedAtMs);
          endpointRef.current.beginUtterance();
          utteranceSamplesRef.current = [res.frameFloat32];
          utteranceVerifiedRef.current = null;
          utteranceVerifyingRef.current = false;

          // Flush pre-roll + speech frames immediately
          const genId = interruptionRef.current?.getGenerationId() ?? 0;
          utteranceSamplesRef.current = res.preRollInt16Chunks.length > 0
            ? res.preRollInt16Chunks.map((chunk) => pcm16ChunksToFloat32([chunk]))
            : [res.frameFloat32];
          if (settingsRef.current.providerMode !== 'ollama-only') {
            for (const pre of res.preRollInt16Chunks) wsRef.current.sendAudioFrame(genId, pre);
          }
          return;
        }
      }

      // 2. Normal speech segment capture & intelligent endpointing
      if (res.onsetJustConfirmed) {
        endpointRef.current.beginUtterance();
        utteranceSamplesRef.current = res.preRollInt16Chunks.length > 0
          ? res.preRollInt16Chunks.map((chunk) => pcm16ChunksToFloat32([chunk]))
          : [res.frameFloat32];
        utteranceVerifiedRef.current = null;
        utteranceVerifyingRef.current = false;

        const genId = interruptionRef.current?.getGenerationId() ?? 0;
        if (settingsRef.current.providerMode !== 'ollama-only') {
          for (const pre of res.preRollInt16Chunks) wsRef.current.sendAudioFrame(genId, pre);
        }
        return;
      }

      if (res.inSpeechSegment) {
        const genId = interruptionRef.current?.getGenerationId() ?? 0;
        if (settingsRef.current.providerMode !== 'ollama-only') {
          wsRef.current.sendAudioFrame(genId, res.frameInt16);
        }
        utteranceSamplesRef.current.push(res.frameFloat32);

        // Secondary Voice Lock speaker verification once ~1.25s (40 frames) collected
        if (
          settingsRef.current.voiceLockEnabled &&
          voiceLockRef.current.hasProfile() &&
          utteranceVerifiedRef.current === null &&
          !utteranceVerifyingRef.current &&
          utteranceSamplesRef.current.length >= 40
        ) {
          utteranceVerifyingRef.current = true;
          const totalLen = utteranceSamplesRef.current.reduce((s, a) => s + a.length, 0);
          const merged = new Float32Array(totalLen);
          let off = 0;
          for (const chunk of utteranceSamplesRef.current) {
            merged.set(chunk, off);
            off += chunk.length;
          }

          void voiceLockRef.current
            .verify(merged, settingsRef.current.voiceLockThreshold)
            .then(({ matched, similarity }) => {
              utteranceVerifiedRef.current = matched;
              utteranceVerifyingRef.current = false;
              setDiagnostics((prev) => ({
                ...prev,
                voiceLockStatus: matched ? 'verified' : 'rejected',
                voiceLockSimilarity: similarity,
              }));

              if (!matched) {
                // Reject unrelated speaker gracefully without generating a duplicate response
                vadRef.current.endSpeechSegment();
                endpointRef.current.reset();
                utteranceSamplesRef.current = [];
                triggerInterruption('voice_lock_reject');
              }
            })
            .catch(() => {
              utteranceVerifiedRef.current = true;
              utteranceVerifyingRef.current = false;
            });
        }

        const decision = endpointRef.current.update(res.isSpeechFrame, 32);
        if (decision.shouldEndTurn) {
          vadRef.current.endSpeechSegment();
          endpointRef.current.reset();

          if (utteranceVerifiedRef.current === false) {
            utteranceSamplesRef.current = [];
            return;
          }

          const completedUtterance = utteranceSamplesRef.current;
          utteranceSamplesRef.current = [];
          clientEouStartedMsRef.current = performance.now();
          firstChunkMeasuredForTurnRef.current = false;
          stateMachineRef.current.transition('PROCESSING');
          if (settingsRef.current.providerMode === 'ollama-only') {
            const utterance = mergeFloat32Chunks(completedUtterance);
            const language = settingsRef.current.language;
            void localSttRef.current.transcribe(utterance, language).then((result) => {
              setDiagnostics((prev) => ({
                ...prev,
                sttLatencyMs: result.latencyMs,
                sttProvider: null,
                sttModel: 'Whisper tiny (on-device)',
              }));
              if (result.text.trim()) {
                wsRef.current.sendJson({ type: 'text_turn', text: result.text.trim() });
              } else {
                setDiagnostics((prev) => ({
                  ...prev,
                  providerErrors: [...prev.providerErrors.slice(-9), 'Local speech recognition did not detect words. Please try again or type your question.'],
                }));
              }
            }).catch((error: unknown) => {
              const message = error instanceof Error ? error.message : 'Local speech recognition failed.';
              setDiagnostics((prev) => ({
                ...prev,
                providerErrors: [...prev.providerErrors.slice(-9), `Local speech recognition: ${message}`],
              }));
            });
          } else {
            wsRef.current.sendJson({
              type: 'audio_stream_end',
              generationId: genId,
            });
          }
        }
      }
    },
    [triggerInterruption]
  );

  // Wire WebSocket events & VAD events once
  useEffect(() => {
    const unsubWsJson = wsRef.current.onEvent(handleServerEvent);
    const unsubWsStatus = wsRef.current.onStatus((wsStatus) => {
      setDiagnostics((prev) => ({ ...prev, wsStatus }));
      if (wsStatus === 'error' && typedTurnQueueRef.current.isAwaitingInterruptAck()) {
        failPendingInterrupt(
          'The connection closed before interruption was confirmed. Please submit your question again.'
        );
      }
      if (wsStatus === 'disconnected' && sessionActiveRef.current) {
        if (typedTurnQueueRef.current.isAwaitingInterruptAck()) {
          failPendingInterrupt(
            'The connection closed before interruption was confirmed. Please submit your question again.'
          );
          return;
        }
        interruptionRef.current?.executeImmediateCancel(activeResponseIdRef.current);
        typedTurnQueueRef.current.clear();
        responsePlaybackTrackerRef.current.clear();
        activeResponseIdRef.current = null;
        activeResponseGenerationIdRef.current = null;
        activeTutorEntryIdRef.current = null;
        activeTutorTextRef.current = '';
        sessionActiveRef.current = false;
        setIsSessionActive(false);
        stateMachineRef.current.transition('DISCONNECTED');
        setErrorMessage('The connection to the tutor was lost. Submit a question to reconnect.');
        void captureRef.current.stop().catch((err) => {
          setErrorMessage(
            `The tutor connection was lost and audio capture cleanup failed: ${err instanceof Error ? err.message : String(err)}`
          );
        });
      }
    });
    const unsubWsAudio = wsRef.current.onAudio((frame) => {
      if (playbackRef.current.isResponseCancelled(frame.responseId, frame.generationId)) {
        playbackRef.current.incrementDiscarded();
        return;
      }

      if (!firstChunkMeasuredForTurnRef.current && clientEouStartedMsRef.current !== null) {
        firstChunkMeasuredForTurnRef.current = true;
        const eouMs = Math.round(performance.now() - clientEouStartedMsRef.current);
        eouSamplesRef.current.push(eouMs);
        firstAudioSamplesRef.current.push(eouMs);
        setDiagnostics((prev) => ({
          ...prev,
          firstAudioLatencyMs: eouMs,
          eouToFirstAudioMs: eouMs,
          firstAudioStats: computePercentiles(firstAudioSamplesRef.current),
          eouStats: computePercentiles(eouSamplesRef.current),
        }));
      }

      activeResponseIdRef.current = frame.responseId;
      activeResponseGenerationIdRef.current = frame.generationId;
      playbackRef.current.enqueuePcm16(frame);
    });

    const unsubVad = vadRef.current.onResult(handleVadFrame);
    const unsubCapture = captureRef.current.onFrame((payload) => {
      vadRef.current.processAudioFrame(payload);
    });

    return () => {
      unsubWsJson();
      unsubWsStatus();
      unsubWsAudio();
      unsubVad();
      unsubCapture();
    };
  }, [failPendingInterrupt, handleServerEvent, handleVadFrame]);

  const startSession = useCallback(async () => {
    setErrorMessage(null);
    stateMachineRef.current.transition('CONNECTING');
    playbackRef.current.resetSession();
    localTtsRef.current?.resetSession();
    responsePlaybackTrackerRef.current.clear();

    try {
      await playbackRef.current.ensureContext();
      let applied: DiagnosticsSnapshot['appliedAudioSettings'] = null;

      try {
        await vadRef.current.init();
        applied = await captureRef.current.start({
          noiseCancellation: settingsRef.current.noiseCancellation,
          noiseStrength: settingsRef.current.noiseStrength,
          autoGainControl: settingsRef.current.autoGainControl,
        });
      } catch (error) {
        if (settingsRef.current.providerMode !== 'ollama-only') throw error;
        const message = error instanceof Error ? error.message : 'Microphone unavailable.';
        setDiagnostics((prev) => ({
          ...prev,
          providerErrors: [...prev.providerErrors.slice(-9), `Microphone unavailable; type questions instead. ${message}`],
        }));
      }

      if (settingsRef.current.providerMode === 'ollama-only') {
        void localSttRef.current.preload().catch((error: unknown) => {
          const message = error instanceof Error ? error.message : 'Could not load Whisper tiny.';
          setDiagnostics((prev) => ({
            ...prev,
            providerErrors: [...prev.providerErrors.slice(-9), `Local speech model: ${message}`],
          }));
        });
      }

      setDiagnostics((prev) => ({
        ...prev,
        appliedAudioSettings: applied,
        voiceLockStatus: settingsRef.current.voiceLockEnabled
          ? voiceLockRef.current.hasProfile()
            ? 'ready'
            : 'unenrolled'
          : 'disabled',
      }));

      if (settingsRef.current.voiceLockEnabled) {
        void voiceLockRef.current.preload();
      }

      await wsRef.current.connect();
      wsRef.current.startSession({
        language: settingsRef.current.language,
        level: settingsRef.current.level,
        subject: settingsRef.current.subject,
        providerMode: settingsRef.current.providerMode,
      });

      setIsSessionActive(true);
      setIsMuted(false);
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Unable to start tutoring session.';
      setErrorMessage(message);
      stateMachineRef.current.transition('ERROR');
      await captureRef.current.stop();
      wsRef.current.disconnect();
      setIsSessionActive(false);
    }
  }, []);

  const endSession = useCallback(async () => {
    interruptionRef.current?.executeImmediateCancel(activeResponseIdRef.current);
    typedTurnQueueRef.current.clear();
    responsePlaybackTrackerRef.current.clear();
    activeResponseIdRef.current = null;
    activeResponseGenerationIdRef.current = null;
    activeTutorEntryIdRef.current = null;
    activeStudentEntryIdRef.current = null;
    activeTutorTextRef.current = '';
    sessionActiveRef.current = false;
    endpointRef.current.reset();
    vadRef.current.reset();
    await captureRef.current.stop();
    wsRef.current.disconnect();
    setIsSessionActive(false);
    setIsMuted(false);
    stateMachineRef.current.forceReset();
  }, []);

  const toggleMute = useCallback(() => {
    const nextMuted = !isMutedRef.current;
    setIsMuted(nextMuted);
    captureRef.current.setMuted(nextMuted);
    if (nextMuted) {
      if (endpointRef.current.isActive()) {
        endpointRef.current.reset();
        vadRef.current.endSpeechSegment();
        wsRef.current.sendJson({
          type: 'audio_stream_end',
          generationId: interruptionRef.current?.getGenerationId() ?? 0,
        });
      }
      stateMachineRef.current.transition('MUTED');
    } else if (sessionActiveRef.current) {
      stateMachineRef.current.transition(
        playbackRef.current.isPlaying() ? 'SPEAKING' : 'LISTENING'
      );
    }
  }, []);

  const manualInterrupt = useCallback(() => {
    if (!sessionActiveRef.current) return;
    triggerInterruption('manual');
  }, [triggerInterruption]);

  const resetConversation = useCallback(() => {
    interruptionRef.current?.executeImmediateCancel(activeResponseIdRef.current);
    typedTurnQueueRef.current.clear();
    responsePlaybackTrackerRef.current.clear();
    activeResponseIdRef.current = null;
    activeResponseGenerationIdRef.current = null;
    activeTutorEntryIdRef.current = null;
    activeTutorTextRef.current = '';
    endpointRef.current.reset();
    vadRef.current.reset();
    setTranscript([]);
    wsRef.current.sendJson({ type: 'reset_conversation' });
  }, []);

  const sendTextTurn = useCallback(
    async (text: string) => {
      const clean = text.trim();
      if (!clean) return;
      if (!sessionActiveRef.current) {
        await startSession();
        dispatchTextTurn(clean);
        return;
      }

      const currentState = stateMachineRef.current.getState();
      const responseNeedsCancellation = Boolean(
        activeResponseIdRef.current ||
          activeResponseGenerationIdRef.current !== null ||
          playbackRef.current.isPlaying() ||
          localTtsRef.current?.isSpeaking() ||
          currentState === 'PROCESSING' ||
          currentState === 'SPEAKING'
      );
      const decision = typedTurnQueueRef.current.submit(clean, responseNeedsCancellation);
      if (decision.type === 'interrupt') {
        triggerInterruption('manual');
      } else if (decision.type === 'send') {
        dispatchTextTurn(decision.text);
      }
    },
    [dispatchTextTurn, startSession, triggerInterruption]
  );

  const updateSettings = useCallback((patch: Partial<SessionSettings>) => {
    setSettings((prev) => {
      const next = { ...prev, ...patch };
      if (
        patch.noiseCancellation !== undefined ||
        patch.noiseStrength !== undefined
      ) {
        captureRef.current.updateGateConfig({
          noiseCancellation: next.noiseCancellation,
          noiseStrength: next.noiseStrength,
        });
      }
      if (patch.voiceLockEnabled !== undefined) {
        if (next.voiceLockEnabled) {
          void voiceLockRef.current.preload();
          setDiagnostics((d) => ({
            ...d,
            voiceLockStatus: voiceLockRef.current.hasProfile() ? 'ready' : 'unenrolled',
          }));
        } else {
          setDiagnostics((d) => ({ ...d, voiceLockStatus: 'disabled', voiceLockSimilarity: null }));
        }
      }
      if (sessionActiveRef.current) {
        wsRef.current.updateSettings({
          language: next.language,
          level: next.level,
          subject: next.subject,
          providerMode: next.providerMode,
        });
      }
      return next;
    });
  }, []);

  const enrollVoiceLock = useCallback(async () => {
    setErrorMessage(null);
    setVoiceLockEnrolling(true);
    voiceLockEnrollingRef.current = true;
    enrollmentSamplesRef.current = [];

    try {
      await vadRef.current.init();
      const shouldStartTempCapture = !sessionActiveRef.current;
      if (shouldStartTempCapture) {
        await captureRef.current.start({
          noiseCancellation: settingsRef.current.noiseCancellation,
          noiseStrength: settingsRef.current.noiseStrength,
          autoGainControl: settingsRef.current.autoGainControl,
        });
      }

      // Record for 6 seconds of spoken enrollment
      await new Promise((r) => setTimeout(r, 6000));

      voiceLockEnrollingRef.current = false;
      if (shouldStartTempCapture) {
        await captureRef.current.stop();
      }

      const chunks = enrollmentSamplesRef.current;
      enrollmentSamplesRef.current = [];
      const total = chunks.reduce((s, c) => s + c.length, 0);
      if (total < 16000 * 1.5) {
        throw new Error('Insufficient speech detected during enrollment. Please speak clearly for 5–6 seconds.');
      }
      const merged = new Float32Array(total);
      let off = 0;
      for (const c of chunks) {
        merged.set(c, off);
        off += c.length;
      }

      const profile = await voiceLockRef.current.enroll(merged);
      setVoiceLockProfileMeta({
        enrolled: true,
        enrolledAtIso: profile.enrolledAtIso,
        sampleSeconds: profile.sampleSeconds,
      });
      updateSettings({ voiceLockEnabled: true });
      setDiagnostics((prev) => ({
        ...prev,
        voiceLockStatus: 'ready',
      }));
    } catch (err) {
      voiceLockEnrollingRef.current = false;
      setErrorMessage(err instanceof Error ? err.message : 'Voice Lock enrollment failed.');
      setDiagnostics((prev) => ({ ...prev, voiceLockStatus: 'error' }));
    } finally {
      setVoiceLockEnrolling(false);
    }
  }, [updateSettings]);

  const deleteVoiceProfile = useCallback(() => {
    voiceLockRef.current.deleteProfile();
    setVoiceLockProfileMeta({ enrolled: false });
    updateSettings({ voiceLockEnabled: false });
    setDiagnostics((prev) => ({
      ...prev,
      voiceLockStatus: 'disabled',
      voiceLockSimilarity: null,
    }));
  }, [updateSettings]);

  // Cleanup all audio & WS resources on unmount
  useEffect(() => {
    return () => {
      typedTurnQueueRef.current.clear();
      void captureRef.current.stop();
      void playbackRef.current.dispose();
      void vadRef.current.dispose();
      localTtsRef.current?.dispose();
      voiceLockRef.current.dispose();
      wsRef.current.disconnect();
    };
  }, []);

  return {
    state,
    settings,
    transcript,
    isSessionActive,
    isMuted,
    errorMessage,
    diagnostics,
    voiceLockEnrolling,
    voiceLockProfileMeta,
    startSession,
    endSession,
    toggleMute,
    manualInterrupt,
    resetConversation,
    sendTextTurn,
    updateSettings,
    enrollVoiceLock,
    deleteVoiceProfile,
  };
}
