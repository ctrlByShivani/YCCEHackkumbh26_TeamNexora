import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  Hand,
  Mic,
  MicOff,
  Moon,
  PhoneOff,
  Settings,
  Sliders,
  Sun,
  Volume2,
} from 'lucide-react';
import { AnuvadLogo } from '../components/brand/AnuvadLogo';
import { AudioReactiveOrb } from '../components/classroom/AudioReactiveOrb';
import { SmartboardRenderer } from '../components/classroom/SmartboardRenderer';
import { TranscriptPane } from '../components/classroom/TranscriptPane';
import { KeytermsDrawer } from '../components/classroom/KeytermsDrawer';
import { LiveKitVoiceBridge } from '../components/classroom/LiveKitVoiceBridge';
import {
  fetchTelemetrySnapshot,
  mintLiveKitToken,
  updateRoomKeyterms,
  updateRoomNoiseCancellation,
  type LiveKitTokenResponse,
} from '../lib/apiClient';
import { getTopicPreset } from '../lib/subjects';
import { useAppStore } from '../stores/appStore';
import type {
  ClassroomState,
  SmartboardItem,
  TranscriptEntry,
  VoiceLanguageCode,
} from '../types/domain';

type MobileTab = 'smartboard' | 'transcript' | 'keyterms';

function formatElapsed(sec: number): string {
  const m = String(Math.floor(sec / 60)).padStart(2, '0');
  const s = String(sec % 60).padStart(2, '0');
  return `${m}:${s}`;
}

export const ClassroomPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const topicParam = searchParams.get('topic');

  const user = useAppStore((s) => s.user);
  const voiceLanguage = useAppStore((s) => s.voiceLanguage);
  const setVoiceLanguage = useAppStore((s) => s.setVoiceLanguage);
  const selectedTopicId = useAppStore((s) => s.selectedTopicId);
  const selectTopic = useAppStore((s) => s.selectTopic);
  const keyterms = useAppStore((s) => s.keyterms);
  const classroomDark = useAppStore((s) => s.classroomDark);
  const setClassroomDark = useAppStore((s) => s.setClassroomDark);
  const speakerVolume = useAppStore((s) => s.speakerVolume);
  const setSpeakerVolume = useAppStore((s) => s.setSpeakerVolume);
  const selectedMicId = useAppStore((s) => s.selectedMicId);
  const setSelectedMicId = useAppStore((s) => s.setSelectedMicId);
  const echoCancellation = useAppStore((s) => s.echoCancellation);
  const noiseSuppression = useAppStore((s) => s.noiseSuppression);
  const deepFilterNetEnabled = useAppStore((s) => s.deepFilterNetEnabled);
  const setAudioProcessing = useAppStore((s) => s.setAudioProcessing);
  const telemetry = useAppStore((s) => s.telemetry);
  const updateTelemetry = useAppStore((s) => s.updateTelemetry);

  const [classroomState, setClassroomState] = useState<ClassroomState>('idle');
  const [sessionCreds, setSessionCreds] = useState<LiveKitTokenResponse | null>(null);
  const [setupRequiredInfo, setSetupRequiredInfo] = useState<LiveKitTokenResponse | null>(null);
  const [micMuted, setMicMuted] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [showKeyterms, setShowKeyterms] = useState(false);
  const [mobileTab, setMobileTab] = useState<MobileTab>('smartboard');
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [transcripts, setTranscripts] = useState<TranscriptEntry[]>([]);
  const [smartboardItems, setSmartboardItems] = useState<SmartboardItem[]>([]);
  const [micDevices, setMicDevices] = useState<MediaDeviceInfo[]>([]);

  const micRmsRef = useRef(0);
  const agentRmsRef = useRef(0);
  const sendControlRef = useRef<((payload: Record<string, unknown>) => Promise<void>) | null>(null);

  useEffect(() => {
    if (topicParam) selectTopic(topicParam);
  }, [topicParam, selectTopic]);

  useEffect(() => {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    navigator.mediaDevices
      .enumerateDevices()
      .then((list) => setMicDevices(list.filter((d) => d.kind === 'audioinput')))
      .catch(() => {});
  }, []);

  // Session elapsed clock while live
  useEffect(() => {
    if (!sessionCreds) {
      setElapsedSec(0);
      return;
    }
    const timer = window.setInterval(() => setElapsedSec((prev) => prev + 1), 1000);
    return () => window.clearInterval(timer);
  }, [sessionCreds]);

  // Poll telemetry lightly during active session
  useEffect(() => {
    if (!sessionCreds?.roomName) return;
    const id = window.setInterval(() => {
      fetchTelemetrySnapshot(sessionCreds.roomName)
        .then((snap) => updateTelemetry(snap))
        .catch(() => {});
    }, 3000);
    return () => window.clearInterval(id);
  }, [sessionCreds?.roomName, updateTelemetry]);

  const activePreset = getTopicPreset(selectedTopicId);

  const handleStartSession = useCallback(async () => {
    setErrorBanner(null);
    setSetupRequiredInfo(null);
    setClassroomState('connecting');
    try {
      const resp = await mintLiveKitToken(
        {
          language: voiceLanguage,
          topicId: selectedTopicId,
          keyterms,
          guestMode: Boolean(user?.isGuest),
          guestId: user?.uid,
        },
        user?.idToken,
      );
      if (resp.voiceMode === 'setup-required' || !resp.token || !resp.serverUrl) {
        setSetupRequiredInfo(resp);
        setClassroomState('idle');
        return;
      }
      setTranscripts([]);
      setSmartboardItems([]);
      setMicMuted(false);
      setSessionCreds(resp);
    } catch (err: unknown) {
      setClassroomState('error');
      setErrorBanner(err instanceof Error ? err.message : 'Unable to start voice session.');
    }
  }, [voiceLanguage, selectedTopicId, keyterms, user]);

  const handleEndSession = useCallback(() => {
    setSessionCreds(null);
    setClassroomState('idle');
    micRmsRef.current = 0;
    agentRmsRef.current = 0;
    updateTelemetry({ connectionHealth: 'disconnected', vadState: 'silence' });
  }, [updateTelemetry]);

  const handleTranscript = useCallback((entry: TranscriptEntry) => {
    setTranscripts((prev) => {
      const idx = prev.findIndex((p) => p.id === entry.id || (!p.isFinal && p.speaker === 'student' && p.turnId === entry.turnId));
      if (idx >= 0) {
        const next = [...prev];
        next[idx] = entry;
        return next;
      }
      return [...prev.slice(-80), entry];
    });
  }, []);

  const handleSmartboard = useCallback((item: SmartboardItem) => {
    setSmartboardItems((prev) => {
      if (prev.some((existing) => existing.id === item.id)) return prev;
      return [...prev.slice(-30), item];
    });
  }, []);

  const handleCancelTurn = useCallback((cancelledTurnId: number) => {
    setTranscripts((prev) =>
      prev.map((t) => (t.turnId === cancelledTurnId && t.speaker === 'tutor' ? { ...t, cancelled: true } : t)),
    );
    setSmartboardItems((prev) =>
      prev.map((s) => (s.turnId === cancelledTurnId ? { ...s, cancelled: true, spokenVisible: false } : s)),
    );
  }, []);

  const handleApplyKeyterms = useCallback(
    async (terms: string[]) => {
      if (!sessionCreds?.roomName) return;
      await sendControlRef.current?.({ type: 'update_keyterms', keyterms: terms });
      await updateRoomKeyterms(sessionCreds.roomName, terms, user?.idToken);
    },
    [sessionCreds?.roomName, user?.idToken],
  );

  const handleToggleDeepFilterNet = useCallback(async () => {
    const next = !deepFilterNetEnabled;
    setAudioProcessing({ deepFilterNetEnabled: next });
    updateTelemetry({ noiseCancellationEnabled: next });
    if (sessionCreds?.roomName) {
      await sendControlRef.current?.({ type: 'set_noise_cancellation', enabled: next }).catch(() => {});
      await updateRoomNoiseCancellation(sessionCreds.roomName, next, user?.idToken).catch(() => {});
    }
  }, [deepFilterNetEnabled, setAudioProcessing, updateTelemetry, sessionCreds?.roomName, user?.idToken]);

  // Accessible keyboard shortcuts outside form inputs
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;
      if (e.key.toLowerCase() === 'm' && sessionCreds) {
        setMicMuted((m) => !m);
      } else if (e.key === 'Escape' && sessionCreds) {
        handleEndSession();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [sessionCreds, handleEndSession]);

  const shellClass = classroomDark
    ? 'min-h-screen bg-[#1A120D] text-[#FFFCF5]'
    : 'min-h-screen bg-[#F5F2E9] text-[#302218]';
  const cardClass = classroomDark
    ? 'border-[#695D52] bg-[#241A14] text-[#FFFCF5]'
    : 'border-[#DED7C9] bg-[#FFFCF5] text-[#302218]';

  return (
    <div className={shellClass}>
      {/* LiveKit headless WebRTC room mounted ONLY after explicit Start voice session */}
      {sessionCreds && (
        <LiveKitVoiceBridge
          serverUrl={sessionCreds.serverUrl}
          token={sessionCreds.token}
          roomName={sessionCreds.roomName}
          micMuted={micMuted}
          speakerVolume={speakerVolume}
          selectedMicId={selectedMicId}
          echoCancellation={echoCancellation}
          noiseSuppression={noiseSuppression}
          voiceLanguage={voiceLanguage}
          idToken={user?.idToken ?? null}
          sendControlRef={sendControlRef}
          micRmsRef={micRmsRef}
          agentRmsRef={agentRmsRef}
          onStateChange={setClassroomState}
          onTranscript={handleTranscript}
          onSmartboard={handleSmartboard}
          onCancelTurn={handleCancelTurn}
          onError={(msg) => setErrorBanner(msg)}
          onDisconnected={handleEndSession}
        />
      )}

      {/* Classroom Header */}
      <header className={`border-b ${classroomDark ? 'border-[#695D52] bg-[#241A14]' : 'border-[#DED7C9] bg-[#FFFCF5]'}`}>
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <Link to="/" aria-label="Return to Anuvad AI home">
              <AnuvadLogo compact dark={classroomDark} />
            </Link>
            <div>
              <p className="font-editorial text-base font-bold leading-tight">
                {activePreset.title}
              </p>
              <div className="flex items-center gap-2 text-xs">
                <span className="font-mono">{formatElapsed(elapsedSec)}</span>
                <span>·</span>
                <span className="font-semibold capitalize">{classroomState}</span>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Tutor spoken language"
              value={voiceLanguage}
              onChange={(e) => setVoiceLanguage(e.target.value as VoiceLanguageCode)}
              className={`min-h-11 rounded-2xl border px-3 text-xs font-semibold ${
                classroomDark
                  ? 'border-[#695D52] bg-[#1A120D] text-[#FFFCF5]'
                  : 'border-[#DED7C9] bg-[#F5F2E9] text-[#302218]'
              }`}
            >
              <option value="mr-IN">Marathi + EN (mr-IN)</option>
              <option value="hi-IN">Hindi + EN (hi-IN)</option>
              <option value="en-IN">Indian English (en-IN)</option>
            </select>

            <button
              type="button"
              onClick={() => setShowKeyterms((prev) => !prev)}
              className={`min-h-11 inline-flex items-center gap-1.5 rounded-2xl border px-3 text-xs font-semibold cursor-pointer ${cardClass}`}
            >
              <Sliders className="h-4 w-4 text-[#B43E16]" aria-hidden="true" />
              <span>Keyterms ({keyterms.length})</span>
            </button>

            <button
              type="button"
              aria-pressed={deepFilterNetEnabled}
              onClick={handleToggleDeepFilterNet}
              className={`min-h-11 inline-flex items-center gap-1.5 rounded-2xl border px-3 text-xs font-semibold cursor-pointer ${
                deepFilterNetEnabled
                  ? 'border-[#19794B] bg-[#19794B]/15 text-[#19794B]'
                  : cardClass
              }`}
              title="Toggle server-side DeepFilterNet3 ONNX noise cancellation before Silero VAD"
            >
              <span>DeepFilterNet3: {deepFilterNetEnabled ? 'ON' : 'OFF'}</span>
            </button>

            <button
              type="button"
              onClick={() => setClassroomDark(!classroomDark)}
              aria-label={classroomDark ? 'Switch to light warm theme' : 'Switch to dark theme'}
              className={`min-h-11 min-w-11 inline-flex items-center justify-center rounded-2xl border cursor-pointer ${cardClass}`}
            >
              {classroomDark ? <Sun className="h-4 w-4 text-[#F8CF35]" /> : <Moon className="h-4 w-4" />}
            </button>

            <Link
              to="/settings"
              aria-label="Classroom settings"
              className={`min-h-11 min-w-11 inline-flex items-center justify-center rounded-2xl border ${cardClass}`}
            >
              <Settings className="h-4 w-4" />
            </Link>

            {sessionCreds && (
              <button
                type="button"
                onClick={handleEndSession}
                className="min-h-11 inline-flex items-center gap-1.5 rounded-2xl bg-[#9E2A2B] px-3.5 text-xs font-semibold text-[#FFFCF5] cursor-pointer"
              >
                <PhoneOff className="h-4 w-4" aria-hidden="true" />
                <span>End</span>
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 py-5 sm:px-6">
        {errorBanner && (
          <div
            role="alert"
            className="mb-4 flex items-center gap-2 rounded-2xl border border-[#9E2A2B]/50 bg-[#9E2A2B]/12 px-4 py-3 text-sm text-[#9E2A2B]"
          >
            <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{errorBanner}</span>
          </div>
        )}

        {setupRequiredInfo && (
          <div className="mb-4 rounded-3xl border border-[#D4AC18] bg-[#F8CF35]/20 p-5 text-[#302218]">
            <h2 className="font-sans text-base font-bold">
              LiveKit / Sarvam Backend Configuration Required
            </h2>
            <p className="mt-1 text-sm leading-relaxed">
              Authentication succeeded as <strong>{setupRequiredInfo.participantIdentity}</strong>,
              but the FastAPI server does not have LiveKit Cloud credentials configured yet.
              Set <code className="font-mono text-xs">LIVEKIT_URL</code>,{' '}
              <code className="font-mono text-xs">LIVEKIT_API_KEY</code>,{' '}
              <code className="font-mono text-xs">LIVEKIT_API_SECRET</code>, and{' '}
              <code className="font-mono text-xs">SARVAM_API_KEY</code> in{' '}
              <code className="font-mono text-xs">backend/.env</code> and run the agent worker (
              <code className="font-mono text-xs">python -m agent.worker dev</code>).
            </p>
          </div>
        )}

        {showKeyterms && (
          <div className="mb-5">
            <KeytermsDrawer onApplyKeyterms={handleApplyKeyterms} dark={classroomDark} />
          </div>
        )}

        <div className="grid gap-5 lg:grid-cols-12">
          {/* Left Voice Control Panel */}
          <section
            aria-label="Voice controls"
            className={`flex flex-col items-center justify-between rounded-3xl border p-6 lg:col-span-4 ${cardClass}`}
          >
            <div className="w-full text-center">
              <p className="text-xs font-bold uppercase tracking-wider text-[#B43E16]">
                Full-Duplex WebRTC Studio
              </p>
              <p className={`mt-1 text-xs ${classroomDark ? 'text-[#DED7C9]' : 'text-[#695D52]'}`}>
                Sample prompt: &ldquo;
                {voiceLanguage === 'hi-IN'
                  ? activePreset.sampleQuestionHi
                  : activePreset.sampleQuestionMr}
                &rdquo;
              </p>
            </div>

            <div className="my-5">
              <AudioReactiveOrb
                state={classroomState}
                micRmsRef={micRmsRef}
                agentRmsRef={agentRmsRef}
                dark={classroomDark}
              />
            </div>

            <div className="w-full space-y-3">
              {!sessionCreds ? (
                <button
                  type="button"
                  onClick={handleStartSession}
                  disabled={classroomState === 'connecting'}
                  className="flex min-h-12 w-full items-center justify-center gap-2 rounded-2xl bg-[#B43E16] px-5 text-sm font-semibold text-[#FFFCF5] hover:bg-[#9C3512] disabled:opacity-60 cursor-pointer"
                >
                  <Mic className="h-4 w-4" aria-hidden="true" />
                  <span>
                    {classroomState === 'connecting'
                      ? 'Connecting voice session…'
                      : 'Start voice session'}
                  </span>
                </button>
              ) : (
                <div className="grid grid-cols-2 gap-2.5">
                  <button
                    type="button"
                    onClick={() => setMicMuted((m) => !m)}
                    className={`min-h-11 inline-flex items-center justify-center gap-1.5 rounded-2xl border px-3 text-sm font-semibold cursor-pointer ${
                      micMuted
                        ? 'border-[#9E2A2B] bg-[#9E2A2B] text-[#FFFCF5]'
                        : 'border-[#19794B] bg-[#19794B] text-[#FFFCF5]'
                    }`}
                  >
                    {micMuted ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
                    <span>{micMuted ? 'Unmute (M)' : 'Mute (M)'}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      sendControlRef.current?.({ type: 'manual_interrupt' }).catch(() => {});
                      setClassroomState('interrupted');
                    }}
                    className="min-h-11 inline-flex items-center justify-center gap-1.5 rounded-2xl border border-[#DED7C9] bg-[#F8CF35] px-3 text-sm font-semibold text-[#302218] cursor-pointer"
                  >
                    <Hand className="h-4 w-4" aria-hidden="true" />
                    <span>Interrupt</span>
                  </button>
                </div>
              )}

              <div className="grid gap-2 pt-2">
                <label className="flex items-center justify-between text-xs font-medium">
                  <span className="inline-flex items-center gap-1.5">
                    <Volume2 className="h-3.5 w-3.5 text-[#19794B]" aria-hidden="true" />
                    Volume
                  </span>
                  <span className="font-mono">{Math.round(speakerVolume * 100)}%</span>
                </label>
                <input
                  type="range"
                  aria-label="Tutor speaker volume"
                  min={0}
                  max={1}
                  step={0.05}
                  value={speakerVolume}
                  onChange={(e) => setSpeakerVolume(Number(e.target.value))}
                  className="w-full accent-[#B43E16]"
                />
                <select
                  aria-label="Microphone device"
                  value={selectedMicId}
                  onChange={(e) => setSelectedMicId(e.target.value)}
                  className={`min-h-11 rounded-xl border px-3 text-xs ${
                    classroomDark
                      ? 'border-[#695D52] bg-[#1A120D] text-[#FFFCF5]'
                      : 'border-[#DED7C9] bg-[#F5F2E9] text-[#302218]'
                  }`}
                >
                  <option value="default">Default microphone</option>
                  {micDevices.map((d, i) => (
                    <option key={d.deviceId || i} value={d.deviceId}>
                      {d.label || `Microphone ${i + 1}`}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </section>

          {/* Mobile Tab Bar */}
          <div className="flex gap-2 lg:hidden" role="tablist" aria-label="Classroom panels">
            {(['smartboard', 'transcript', 'keyterms'] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                role="tab"
                aria-selected={mobileTab === tab}
                onClick={() => setMobileTab(tab)}
                className={`min-h-11 flex-1 rounded-2xl border text-xs font-bold capitalize cursor-pointer ${
                  mobileTab === tab
                    ? 'border-[#B43E16] bg-[#B43E16] text-[#FFFCF5]'
                    : cardClass
                }`}
              >
                {tab}
              </button>
            ))}
          </div>

          {/* Right Smartboard & Transcript Split */}
          <section className="grid gap-5 lg:col-span-8 lg:grid-cols-12">
            <div
              className={`rounded-3xl border p-5 lg:col-span-7 lg:flex lg:h-[520px] lg:flex-col ${cardClass} ${
                mobileTab === 'smartboard' ? 'flex h-[420px] flex-col' : 'hidden lg:flex'
              }`}
            >
              <div className="mb-3 flex items-center justify-between border-b border-[#DED7C9]/40 pb-2.5">
                <h2 className="font-editorial text-lg font-bold">Visual Smartboard</h2>
                <span className="text-xs font-medium text-[#695D52]">KaTeX · Code · SVG</span>
              </div>
              <SmartboardRenderer
                items={smartboardItems}
                dark={classroomDark}
                topicStarterPrompt={activePreset.starterPrompt}
              />
            </div>

            <div
              className={`rounded-3xl border p-5 lg:col-span-5 lg:flex lg:h-[520px] lg:flex-col ${cardClass} ${
                mobileTab === 'transcript' ? 'flex h-[420px] flex-col' : 'hidden lg:flex'
              }`}
            >
              <div className="mb-3 flex items-center justify-between border-b border-[#DED7C9]/40 pb-2.5">
                <h2 className="font-editorial text-lg font-bold">Live Transcript</h2>
                <span className="text-xs font-medium text-[#19794B]">Code-mixed</span>
              </div>
              <TranscriptPane entries={transcripts} dark={classroomDark} />
            </div>

            {mobileTab === 'keyterms' && (
              <div className="lg:hidden">
                <KeytermsDrawer onApplyKeyterms={handleApplyKeyterms} dark={classroomDark} />
              </div>
            )}
          </section>
        </div>

        {/* Compact Telemetry Footer */}
        <footer
          className={`mt-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3 text-xs ${cardClass}`}
        >
          <div className="flex flex-wrap items-center gap-4">
            <span className="inline-flex items-center gap-1.5 font-semibold">
              <Activity className="h-4 w-4 text-[#B43E16]" aria-hidden="true" />
              Server p50 TTFA:{' '}
              {telemetry.serverTtfaP50Ms !== null ? `${telemetry.serverTtfaP50Ms} ms` : 'Not measured'}
            </span>
            <span>
              Browser audible p50:{' '}
              {telemetry.browserTtfaP50Ms !== null ? `${telemetry.browserTtfaP50Ms} ms` : 'Not measured'}
            </span>
            <span>Turn #{telemetry.activeTurnId}</span>
            <span>Silero VAD: {telemetry.vadState}</span>
            <span>
              DeepFilterNet3: {deepFilterNetEnabled ? 'ON' : 'OFF'}
              {telemetry.denoiserAvgFrameMs !== null && telemetry.denoiserAvgFrameMs !== undefined
                ? ` (${telemetry.denoiserAvgFrameMs} ms/frame)`
                : ''}
            </span>
          </div>
          <Link to="/engineering" className="font-semibold text-[#B43E16] underline">
            Open Engineering Dashboard
          </Link>
        </footer>
      </main>
    </div>
  );
};
