import React, { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Activity, AlertCircle, CheckCircle2 } from 'lucide-react';
import { SiteHeader } from '../components/layout/SiteHeader';
import { SiteFooter } from '../components/layout/SiteFooter';
import {
  fetchBackendHealth,
  fetchTelemetrySnapshot,
  type BackendHealthResponse,
} from '../lib/apiClient';
import { useAppStore } from '../stores/appStore';

function formatMs(val: number | null): string {
  return val === null ? 'Not measured' : `${val.toFixed(1)} ms`;
}

export const EngineeringPage: React.FC = () => {
  const telemetry = useAppStore((s) => s.telemetry);
  const updateTelemetry = useAppStore((s) => s.updateTelemetry);

  const [health, setHealth] = useState<BackendHealthResponse | null>(null);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    setFetchError(null);
    try {
      const [h, t] = await Promise.all([fetchBackendHealth(), fetchTelemetrySnapshot()]);
      setHealth(h);
      updateTelemetry(t);
    } catch (err: unknown) {
      setFetchError(err instanceof Error ? err.message : 'Unable to reach backend telemetry.');
    } finally {
      setLoading(false);
    }
  }, [updateTelemetry]);

  useEffect(() => {
    refresh();
    const id = window.setInterval(refresh, 4000);
    return () => window.clearInterval(id);
  }, [refresh]);

  const cards = [
    {
      label: 'Server TTFA p50 (target <900 ms)',
      value: formatMs(telemetry.serverTtfaP50Ms),
      note: 'Server monotonic VAD speech_end -> TTS first frame',
    },
    {
      label: 'Server TTFA p95 (target <1500 ms)',
      value: formatMs(telemetry.serverTtfaP95Ms),
      note: `Samples measured: ${telemetry.sampleCount}`,
    },
    {
      label: 'Browser Audible TTFA p50',
      value: formatMs(telemetry.browserTtfaP50Ms),
      note: 'Browser performance.now() mic silence -> WebAudio RMS output',
    },
    {
      label: 'Barge-in Cutoff p50 (target <300 ms)',
      value: formatMs(telemetry.bargeInCutoffP50Ms),
      note: 'VAD speech_start -> playback silence',
    },
  ];

  return (
    <div className="min-h-screen bg-[#F5F2E9] text-[#302218]">
      <SiteHeader />
      <main id="main-content" className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[#33251D] px-3 py-1 text-xs font-bold text-[#FFFCF5]">
              <Activity className="h-3.5 w-3.5 text-[#F8CF35]" aria-hidden="true" />
              Engineering Telemetry
            </span>
            <h1 className="mt-3 font-editorial text-3xl font-bold">
              Real-Time Latency &amp; Pipeline Health
            </h1>
            <p className="mt-1 text-sm text-[#695D52]">
              Unmeasured metrics remain &ldquo;Not measured&rdquo;; server and browser clocks are
              kept strictly separate.
            </p>
          </div>
          <button
            type="button"
            onClick={refresh}
            className="min-h-11 inline-flex items-center gap-2 rounded-2xl border border-[#DED7C9] bg-[#FFFCF5] px-4 text-sm font-semibold text-[#302218] hover:bg-[#EFE9DA] cursor-pointer"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>Refresh</span>
          </button>
        </div>

        {fetchError && (
          <div
            role="alert"
            className="mt-6 flex items-center gap-2 rounded-2xl border border-[#9E2A2B]/40 bg-[#9E2A2B]/10 p-4 text-sm text-[#7F2021]"
          >
            <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
            <span>Backend unreachable: {fetchError}</span>
          </div>
        )}

        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {cards.map((c) => (
            <div
              key={c.label}
              className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-5"
            >
              <p className="text-xs font-bold uppercase tracking-wider text-[#695D52]">{c.label}</p>
              <p className="mt-2 font-editorial text-2xl font-bold text-[#302218]">{c.value}</p>
              <p className="mt-1 text-xs text-[#695D52]">{c.note}</p>
            </div>
          ))}
        </div>

        <div className="mt-6 grid gap-6 lg:grid-cols-12">
          <section className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-6 lg:col-span-5">
            <h2 className="font-sans text-base font-bold">Live Session State</h2>
            <dl className="mt-4 space-y-2.5 text-sm">
              <div className="flex justify-between border-b border-[#DED7C9]/60 pb-2">
                <dt className="text-[#695D52]">Connection health</dt>
                <dd className="font-semibold capitalize">{telemetry.connectionHealth}</dd>
              </div>
              <div className="flex justify-between border-b border-[#DED7C9]/60 pb-2">
                <dt className="text-[#695D52]">Noise cancellation</dt>
                <dd className="font-mono">
                  {telemetry.noiseCancellation ?? 'deepfilternet3-onnx'} (
                  {telemetry.noiseCancellationEnabled === false ? 'OFF' : 'ON'}
                  {telemetry.denoiserAvgFrameMs !== null &&
                  telemetry.denoiserAvgFrameMs !== undefined
                    ? ` · ${telemetry.denoiserAvgFrameMs} ms/50ms`
                    : ''}
                  )
                </dd>
              </div>
              <div className="flex justify-between border-b border-[#DED7C9]/60 pb-2">
                <dt className="text-[#695D52]">VAD state ({telemetry.vadProvider ?? 'silero-vad'})</dt>
                <dd className="font-semibold capitalize">{telemetry.vadState}</dd>
              </div>
              <div className="flex justify-between border-b border-[#DED7C9]/60 pb-2">
                <dt className="text-[#695D52]">Active language</dt>
                <dd className="font-mono">{telemetry.activeLanguage}</dd>
              </div>
              <div className="flex justify-between border-b border-[#DED7C9]/60 pb-2">
                <dt className="text-[#695D52]">Keyterms loaded</dt>
                <dd className="font-mono">
                  {telemetry.keytermsCount}/50 ({telemetry.keytermsProviderMode})
                </dd>
              </div>
              <div className="flex justify-between border-b border-[#DED7C9]/60 pb-2">
                <dt className="text-[#695D52]">Stale audio chunks dropped</dt>
                <dd className="font-mono">{telemetry.staleAudioEvents}</dd>
              </div>
              <div className="flex justify-between pb-1">
                <dt className="text-[#695D52]">False interruptions</dt>
                <dd className="font-mono">{telemetry.falseInterruptions}</dd>
              </div>
            </dl>
            <div className="mt-4 rounded-2xl bg-[#F5F2E9] p-3 text-xs text-[#695D52]">
              <strong>Partial transcript:</strong>{' '}
              {telemetry.partialTranscript || 'None active'}
            </div>
          </section>

          <section className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-6 lg:col-span-7">
            <h2 className="font-sans text-base font-bold">Provider &amp; Measurement Methodology</h2>
            {health && (
              <div className="mt-3 space-y-2 text-xs">
                <div className="flex flex-wrap gap-2">
                  <span className="inline-flex items-center gap-1 rounded-full bg-[#F5F2E9] px-3 py-1 font-semibold">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#19794B]" aria-hidden="true" />
                    STT: {health.models.stt}
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-full bg-[#F5F2E9] px-3 py-1 font-semibold">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#19794B]" aria-hidden="true" />
                    TTS: {health.models.tts}
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-full bg-[#F5F2E9] px-3 py-1 font-semibold">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#19794B]" aria-hidden="true" />
                    LLM: {health.models.llm}
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-full bg-[#F5F2E9] px-3 py-1 font-semibold">
                    <CheckCircle2 className="h-3.5 w-3.5 text-[#19794B]" aria-hidden="true" />
                    Denoise + VAD: {health.models.noiseCancellation ?? 'deepfilternet3-onnx'} +{' '}
                    {health.models.vad ?? 'silero-vad'}
                  </span>
                </div>
                {health.limitations.length > 0 && (
                  <ul className="list-disc pl-5 text-[#B43E16]">
                    {health.limitations.map((lim) => (
                      <li key={lim}>{lim}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            <div className="mt-4 space-y-2 text-xs leading-relaxed text-[#695D52]">
              <p>
                <strong>Server clock domain:</strong> Python{' '}
                <code className="font-mono">time.perf_counter()</code> records VAD{' '}
                <code className="font-mono">speech_end</code> through Sarvam STT final, LLM first
                phrase, and Bulbul TTS first synthesized audio frame.
              </p>
              <p>
                <strong>Browser audible domain:</strong> Browser{' '}
                <code className="font-mono">performance.now()</code> measures local mic RMS silence
                to WebAudio <code className="font-mono">AnalyserNode</code> remote RMS crossing
                (which includes WebRTC network + jitter-buffer delay without subtracting server
                timestamps across machines).
              </p>
            </div>
          </section>
        </div>

        {/* Turn Timing Table */}
        <section className="mt-6 overflow-hidden rounded-3xl border border-[#DED7C9] bg-[#FFFCF5]">
          <div className="border-b border-[#DED7C9] px-6 py-4">
            <h2 className="font-sans text-base font-bold">Measured Turns</h2>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#F5F2E9] text-[#695D52]">
                <tr>
                  <th className="px-4 py-3">Turn ID</th>
                  <th className="px-4 py-3">Language</th>
                  <th className="px-4 py-3">Server TTFA</th>
                  <th className="px-4 py-3">Browser Audible TTFA</th>
                  <th className="px-4 py-3">Barge-In Cutoff</th>
                  <th className="px-4 py-3">Stale Dropped</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#DED7C9]">
                {telemetry.recentTurns.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-6 text-center text-[#695D52]">
                      Not measured yet — start a live voice session in /classroom to capture real
                      turn timings.
                    </td>
                  </tr>
                ) : (
                  telemetry.recentTurns.map((t) => (
                    <tr key={t.turnId}>
                      <td className="px-4 py-3 font-mono font-bold">#{t.turnId}</td>
                      <td className="px-4 py-3 font-mono">{t.language ?? telemetry.activeLanguage}</td>
                      <td className="px-4 py-3 font-mono">{formatMs(t.serverTtfaMs ?? null)}</td>
                      <td className="px-4 py-3 font-mono">
                        {formatMs(t.browserAudibleTtfaMs ?? null)}
                      </td>
                      <td className="px-4 py-3 font-mono">{formatMs(t.bargeInCutoffMs ?? null)}</td>
                      <td className="px-4 py-3 font-mono">{t.staleAudioDropped ?? 0}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </main>
      <SiteFooter />
    </div>
  );
};
