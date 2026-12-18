import React, { useEffect, useRef } from 'react';
import {
  LiveKitRoom,
  RoomAudioRenderer,
  useLocalParticipant,
  useRoomContext,
  useVoiceAssistant,
} from '@livekit/components-react';
import { ConnectionState, MediaDeviceFailure, RoomEvent } from 'livekit-client';
import type {
  ClassroomState,
  SmartboardItem,
  TranscriptEntry,
  VoiceLanguageCode,
} from '../../types/domain';
import { postBrowserTelemetry } from '../../lib/apiClient';
import { useAppStore } from '../../stores/appStore';

interface BridgeCallbacks {
  micRmsRef: React.MutableRefObject<number>;
  agentRmsRef: React.MutableRefObject<number>;
  onStateChange: (state: ClassroomState) => void;
  onTranscript: (entry: TranscriptEntry) => void;
  onSmartboard: (item: SmartboardItem) => void;
  onCancelTurn: (turnId: number) => void;
  onError: (msg: string) => void;
}

interface InnerSessionProps extends BridgeCallbacks {
  roomName: string;
  micMuted: boolean;
  speakerVolume: number;
  voiceLanguage: VoiceLanguageCode;
  idToken: string | null;
  sendControlRef: React.MutableRefObject<((payload: Record<string, unknown>) => Promise<void>) | null>;
}

const RoomObserver: React.FC<InnerSessionProps> = ({
  roomName,
  micMuted,
  speakerVolume,
  voiceLanguage,
  idToken,
  micRmsRef,
  agentRmsRef,
  onStateChange,
  onTranscript,
  onSmartboard,
  onCancelTurn,
  onError,
  sendControlRef,
}) => {
  const room = useRoomContext();
  const { state: agentState, audioTrack } = useVoiceAssistant();
  const { localParticipant, microphoneTrack } = useLocalParticipant();
  const updateTelemetry = useAppStore((s) => s.updateTelemetry);

  const localMuteBargeInRef = useRef(false);
  const currentTurnRef = useRef(0);
  const localSpeechEndPerfRef = useRef<number | null>(null);
  const localBargeStartPerfRef = useRef<number | null>(null);
  const prevMicSpeakingRef = useRef(false);

  // Sync mute toggle to LiveKit local mic track
  useEffect(() => {
    localParticipant.setMicrophoneEnabled(!micMuted).catch((err: unknown) => {
      const msg = err instanceof Error ? err.message : 'Microphone permission denied';
      if (msg.toLowerCase().includes('permission') || msg.toLowerCase().includes('notallowed')) {
        onStateChange('permission-denied');
      } else {
        onError(msg);
      }
    });
  }, [micMuted, localParticipant, onStateChange, onError]);

  // Expose reliable DataChannel sender for mid-session keyterms & language switches
  useEffect(() => {
    sendControlRef.current = async (payload: Record<string, unknown>) => {
      const encoded = new TextEncoder().encode(JSON.stringify(payload));
      await room.localParticipant.publishData(encoded, {
        reliable: true,
        topic: 'anuvad.control',
      });
    };
    return () => {
      sendControlRef.current = null;
    };
  }, [room, sendControlRef]);

  // Push language switch over DataChannel when changed mid-session
  useEffect(() => {
    if (room.state !== ConnectionState.Connected) return;
    sendControlRef.current?.({ type: 'update_language', language: voiceLanguage }).catch(() => {});
  }, [voiceLanguage, room.state, sendControlRef]);

  // Map LiveKit agent & room connection states cleanly
  useEffect(() => {
    if (room.state === ConnectionState.Reconnecting) {
      onStateChange('reconnecting');
      updateTelemetry({ connectionHealth: 'reconnecting' });
      return;
    }
    if (room.state === ConnectionState.Connected) {
      updateTelemetry({ connectionHealth: 'connected' });
    }
    if (agentState === 'speaking') {
      localMuteBargeInRef.current = false;
      onStateChange('speaking');
    } else if (agentState === 'thinking') {
      onStateChange('thinking');
    } else if (agentState === 'listening') {
      onStateChange('listening');
    } else if (agentState === 'connecting' || agentState === 'initializing') {
      onStateChange('connecting');
    } else if (agentState === 'failed') {
      onStateChange('error');
    }
  }, [agentState, room.state, onStateChange, updateTelemetry]);

  // Real WebAudio AnalyserNode RMS metering + browser audible timing
  useEffect(() => {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;

    const ctx = new AudioCtx();
    let rafId = 0;

    const setupAnalyser = (mediaTrack?: MediaStreamTrack): AnalyserNode | null => {
      if (!mediaTrack) return null;
      const stream = new MediaStream([mediaTrack]);
      const src = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      src.connect(analyser);
      return analyser;
    };

    const micMediaTrack = microphoneTrack?.track?.mediaStreamTrack;
    const agentMediaTrack = audioTrack?.publication?.track?.mediaStreamTrack;
    const micAnalyser = setupAnalyser(micMediaTrack);
    const agentAnalyser = setupAnalyser(agentMediaTrack);
    const buf = new Uint8Array(128);

    const computeRms = (analyser: AnalyserNode | null): number => {
      if (!analyser) return 0;
      analyser.getByteTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i++) {
        const v = ((buf[i] ?? 128) - 128) / 128;
        sum += v * v;
      }
      return Math.sqrt(sum / buf.length);
    };

    const tick = () => {
      const mRms = micMuted ? 0 : computeRms(micAnalyser);
      const aRms = localMuteBargeInRef.current ? 0 : computeRms(agentAnalyser);
      micRmsRef.current = mRms;
      agentRmsRef.current = aRms;

      // Local monotonic browser-clock tracking for speech-end -> first audible TTS
      const speakingNow = mRms > 0.045;
      if (speakingNow && !prevMicSpeakingRef.current) {
        prevMicSpeakingRef.current = true;
        if (agentState === 'speaking') {
          localBargeStartPerfRef.current = performance.now();
          localMuteBargeInRef.current = true;
          onStateChange('interrupted');
        }
      } else if (!speakingNow && prevMicSpeakingRef.current) {
        prevMicSpeakingRef.current = false;
        localSpeechEndPerfRef.current = performance.now();
      }

      if (aRms > 0.025 && localSpeechEndPerfRef.current !== null) {
        const audibleTtfa = Math.round(performance.now() - localSpeechEndPerfRef.current);
        localSpeechEndPerfRef.current = null;
        if (audibleTtfa > 0 && audibleTtfa < 20000 && currentTurnRef.current > 0) {
          postBrowserTelemetry(
            {
              roomName,
              turnId: currentTurnRef.current,
              browserAudibleTtfaMs: audibleTtfa,
            },
            idToken,
          ).catch(() => {});
        }
      }

      if (aRms < 0.008 && localBargeStartPerfRef.current !== null) {
        const cutoffMs = Math.round(performance.now() - localBargeStartPerfRef.current);
        localBargeStartPerfRef.current = null;
        postBrowserTelemetry(
          {
            roomName,
            turnId: currentTurnRef.current,
            bargeInCutoffMs: cutoffMs,
          },
          idToken,
        ).catch(() => {});
      }

      rafId = requestAnimationFrame(tick);
    };

    rafId = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(rafId);
      micRmsRef.current = 0;
      agentRmsRef.current = 0;
      ctx.close().catch(() => {});
    };
  }, [
    microphoneTrack,
    audioTrack,
    micMuted,
    agentState,
    roomName,
    idToken,
    micRmsRef,
    agentRmsRef,
    onStateChange,
  ]);

  // Listen for server DataChannel streams: transcript, smartboard, control, telemetry
  useEffect(() => {
    const onData = (payload: Uint8Array, _p: unknown, _k: unknown, topic?: string) => {
      try {
        const msg = JSON.parse(new TextDecoder().decode(payload)) as Record<string, unknown>;
        if (topic === 'anuvad.transcript') {
          const entry = msg as unknown as TranscriptEntry;
          if (entry.turnId >= currentTurnRef.current) {
            currentTurnRef.current = entry.turnId;
          }
          if (!entry.isFinal) {
            updateTelemetry({ partialTranscript: entry.text });
          } else {
            updateTelemetry({ partialTranscript: '' });
          }
          onTranscript(entry);
        } else if (topic === 'anuvad.smartboard') {
          const card = msg as unknown as SmartboardItem;
          if (card.turnId >= currentTurnRef.current) {
            onSmartboard(card);
          }
        } else if (topic === 'anuvad.control') {
          if (msg.type === 'barge_in_interrupt') {
            const newTurn = Number(msg.turnId ?? 0);
            if (newTurn > currentTurnRef.current) {
              onCancelTurn(currentTurnRef.current);
              currentTurnRef.current = newTurn;
            }
            localMuteBargeInRef.current = true;
            onStateChange('interrupted');
            updateTelemetry({ vadState: 'barge-in', activeTurnId: newTurn });
          }
        } else if (topic === 'anuvad.telemetry') {
          if (typeof msg.serverTtfaMs === 'number') {
            updateTelemetry({ activeTurnId: Number(msg.turnId ?? currentTurnRef.current) });
          }
          if (msg.type === 'audio_pipeline') {
            updateTelemetry({
              vadProvider: typeof msg.vadProvider === 'string' ? msg.vadProvider : 'silero-vad',
              noiseCancellationEnabled:
                typeof msg.noiseCancellationEnabled === 'boolean'
                  ? msg.noiseCancellationEnabled
                  : undefined,
              denoiserAvgFrameMs:
                typeof msg.denoiserAvgFrameMs === 'number' ? msg.denoiserAvgFrameMs : null,
            });
          }
        }
      } catch {
        // Ignore malformed packets
      }
    };

    room.on(RoomEvent.DataReceived, onData);
    return () => {
      room.off(RoomEvent.DataReceived, onData);
    };
  }, [room, onTranscript, onSmartboard, onCancelTurn, onStateChange, updateTelemetry]);

  const effectiveVolume = localMuteBargeInRef.current ? 0 : speakerVolume;
  return <RoomAudioRenderer volume={effectiveVolume} />;
};

interface LiveKitVoiceBridgeProps extends BridgeCallbacks {
  serverUrl: string;
  token: string;
  roomName: string;
  micMuted: boolean;
  speakerVolume: number;
  selectedMicId: string;
  echoCancellation: boolean;
  noiseSuppression: boolean;
  voiceLanguage: VoiceLanguageCode;
  idToken: string | null;
  sendControlRef: React.MutableRefObject<((payload: Record<string, unknown>) => Promise<void>) | null>;
  onDisconnected: () => void;
}

export const LiveKitVoiceBridge: React.FC<LiveKitVoiceBridgeProps> = ({
  serverUrl,
  token,
  roomName,
  micMuted,
  speakerVolume,
  selectedMicId,
  echoCancellation,
  noiseSuppression,
  voiceLanguage,
  idToken,
  sendControlRef,
  onDisconnected,
  ...callbacks
}) => (
  <LiveKitRoom
    serverUrl={serverUrl}
    token={token}
    connect={true}
    audio={{
      echoCancellation,
      noiseSuppression,
      autoGainControl: true,
      deviceId: selectedMicId !== 'default' ? selectedMicId : undefined,
    }}
    video={false}
    options={{
      adaptiveStream: false,
      dynacast: false,
      publishDefaults: {
        audioPreset: { maxBitrate: 32_000 },
        dtx: true,
        red: true,
      },
    }}
    onConnected={() => callbacks.onStateChange('listening')}
    onDisconnected={() => {
      callbacks.onStateChange('idle');
      onDisconnected();
    }}
    onError={(err) => {
      const msg = err.message || 'LiveKit connection error';
      if (msg.toLowerCase().includes('permission') || msg.toLowerCase().includes('notallowed')) {
        callbacks.onStateChange('permission-denied');
      } else {
        callbacks.onStateChange('error');
      }
      callbacks.onError(msg);
    }}
    onMediaDeviceFailure={(failure) => {
      if (failure === MediaDeviceFailure.PermissionDenied) {
        callbacks.onStateChange('permission-denied');
      }
      callbacks.onError(`Media device failure (${failure ?? 'microphone'})`);
    }}
  >
    <RoomObserver
      roomName={roomName}
      micMuted={micMuted}
      speakerVolume={speakerVolume}
      voiceLanguage={voiceLanguage}
      idToken={idToken}
      sendControlRef={sendControlRef}
      {...callbacks}
    />
  </LiveKitRoom>
);
