import { useState } from 'react';
import { Activity, ChevronDown, ChevronUp } from 'lucide-react';
import type { DiagnosticsSnapshot, LatencyPercentileStats } from '../types/tutor';
import { getProviderLabel } from '../utils/providerDisplay';

interface DiagnosticsPanelProps {
  diagnostics: DiagnosticsSnapshot;
  isDark: boolean;
}

function fmtMs(val: number | null | undefined): string {
  if (val === null || val === undefined) return '—';
  return `${val} ms`;
}

function formatStats(stats: LatencyPercentileStats): string {
  if (stats.count === 0) return '— (0 samples)';
  return `p50 ${stats.p50Ms}ms · p95 ${stats.p95Ms}ms · max ${stats.maxMs}ms (n=${stats.count})`;
}

export function DiagnosticsPanel({ diagnostics, isDark }: DiagnosticsPanelProps) {
  const [expanded, setExpanded] = useState(false);

  const cardBg = isDark
    ? 'border-zinc-800 bg-zinc-900/60 text-zinc-200'
    : 'border-zinc-200 bg-white text-zinc-800 shadow-sm';

  const cellBg = isDark ? 'bg-zinc-950/60 border-zinc-800/80' : 'bg-zinc-50 border-zinc-200';

  return (
    <div className={`rounded-2xl border transition-colors ${cardBg}`}>
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between px-4 py-3 text-left cursor-pointer"
      >
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider opacity-80">
          <Activity className="h-4 w-4 text-indigo-400" />
          <span>Developer Diagnostics (Measured Telemetry)</span>
        </div>
        <div className="flex items-center gap-3 text-xs opacity-70">
          <span>
            {diagnostics.activeProvider
              ? `LLM: ${getProviderLabel(diagnostics.activeProvider)} · ${diagnostics.activeModel}`
              : 'Idle'}
          </span>
          {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </div>
      </button>

      {expanded && (
        <div className="border-t border-zinc-800/30 px-4 py-4 space-y-4 text-xs">
          {/* Live numeric metrics grid */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            <MetricCell label="WS Status" value={diagnostics.wsStatus} cellBg={cellBg} />
            <MetricCell label="Network RTT" value={fmtMs(diagnostics.rttMs)} cellBg={cellBg} />
            <MetricCell
              label="Silero VAD Prob"
              value={`${(diagnostics.vadProbability * 100).toFixed(1)}%`}
              cellBg={cellBg}
            />
            <MetricCell
              label="Noise Gate"
              value={diagnostics.gateOpen ? 'OPEN' : 'CLOSED'}
              cellBg={cellBg}
            />
            <MetricCell
              label="Mic RMS / Floor"
              value={`${diagnostics.micRms.toFixed(4)} / ${diagnostics.noiseFloor.toFixed(4)}`}
              cellBg={cellBg}
            />
            <MetricCell
              label="Playback Buffer"
              value={fmtMs(diagnostics.playbackBufferMs)}
              cellBg={cellBg}
            />
            <MetricCell
              label="Discarded Chunks"
              value={String(diagnostics.audioChunksDiscarded)}
              cellBg={cellBg}
            />
            <MetricCell
              label="STT Latency"
              value={fmtMs(diagnostics.sttLatencyMs)}
              cellBg={cellBg}
            />
            <MetricCell
              label="Speech Recognition"
              value={
                diagnostics.sttProvider
                  ? `${getProviderLabel(diagnostics.sttProvider)} (${diagnostics.sttProvider === 'ollama' ? 'Local' : 'Cloud'}) · ${diagnostics.sttModel ?? 'model not reported'}`
                  : 'Not reported by backend'
              }
              cellBg={cellBg}
            />
            <MetricCell
              label="Time to 1st Token"
              value={fmtMs(diagnostics.ttftMs)}
              cellBg={cellBg}
            />
            <MetricCell
              label="1st Audio / EOU"
              value={`${fmtMs(diagnostics.firstAudioLatencyMs)} / ${fmtMs(diagnostics.eouToFirstAudioMs)}`}
              cellBg={cellBg}
            />
            <MetricCell
              label="Last Interruption"
              value={`${fmtMs(diagnostics.interruptionLatencyMs)} (local ${fmtMs(diagnostics.localCancellationMs)})`}
              cellBg={cellBg}
            />
            <MetricCell
              label="Voice Lock"
              value={
                diagnostics.voiceLockSimilarity !== null
                  ? `${diagnostics.voiceLockStatus} (${diagnostics.voiceLockSimilarity})`
                  : diagnostics.voiceLockStatus
              }
              cellBg={cellBg}
            />
          </div>

          {/* Percentile statistics */}
          <div className={`rounded-xl border p-3 space-y-1.5 ${cellBg}`}>
            <div className="font-semibold opacity-80">Observed Latency Percentiles</div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 font-mono text-[11px]">
              <div>Interruption: {formatStats(diagnostics.interruptionStats)}</div>
              <div>First Audio: {formatStats(diagnostics.firstAudioStats)}</div>
              <div>EOU → Audio: {formatStats(diagnostics.eouStats)}</div>
            </div>
          </div>

          {/* Audio constraints & TTS status */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <div className={`rounded-xl border p-3 ${cellBg}`}>
              <div className="font-semibold opacity-80 mb-1">Applied Mic Pipeline</div>
              {diagnostics.appliedAudioSettings ? (
                <div className="font-mono text-[11px] opacity-80">
                  AEC={String(diagnostics.appliedAudioSettings.echoCancellation)} · NS=
                  {String(diagnostics.appliedAudioSettings.noiseSuppression)} · AGC=
                  {String(diagnostics.appliedAudioSettings.autoGainControl)} · Rate=
                  {diagnostics.appliedAudioSettings.sampleRate ?? '—'}Hz
                </div>
              ) : (
                <div className="opacity-60">Microphone inactive</div>
              )}
            </div>

            <div className={`rounded-xl border p-3 ${cellBg}`}>
              <div className="font-semibold opacity-80 mb-1">Active Speech Output</div>
              <div className="font-mono text-[11px] opacity-80">{diagnostics.ttsEngine}</div>
              {diagnostics.ttsNotice && (
                <div className="mt-1 text-amber-400">{diagnostics.ttsNotice}</div>
              )}
            </div>
          </div>

          {/* Provider Quota Exposure */}
          {diagnostics.quota && (
            <div className={`rounded-xl border p-3 space-y-1.5 ${cellBg}`}>
              <div className="font-semibold opacity-80">Provider Availability and Quota</div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 font-mono text-[11px]">
                {Object.values(diagnostics.quota).map((q) => {
                  return (
                    <div key={q.provider} className="space-y-0.5">
                      <div className="font-semibold">
                        {getProviderLabel(q.provider)} ({q.provider === 'ollama' ? 'Local' : 'Cloud'})
                      </div>
                      <div>
                        Usable={String(q.available && !q.exhausted)} · SessionTokens=
                        {q.sessionTokensUsed}
                      </div>
                      {q.remainingRequests !== null && (
                        <div>
                          Requests={q.remainingRequests}/{q.limitRequests ?? '?'}
                        </div>
                      )}
                      {q.remainingTokens !== null && (
                        <div>
                          Tokens={q.remainingTokens}/{q.limitTokens ?? '?'}
                        </div>
                      )}
                      {q.lastError && <div className="text-rose-400 truncate">{q.lastError}</div>}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {diagnostics.providerErrors.length > 0 && (
            <div className={`rounded-xl border p-3 ${cellBg}`}>
              <div className="font-semibold text-rose-400 mb-1">Recent Provider Errors</div>
              <ul className="space-y-1 font-mono text-[11px] text-rose-300/90">
                {diagnostics.providerErrors.map((err, i) => (
                  <li key={i} className="truncate">
                    {err}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function MetricCell({
  label,
  value,
  cellBg,
}: {
  label: string;
  value: string;
  cellBg: string;
}) {
  return (
    <div className={`rounded-xl border px-3 py-2 ${cellBg}`}>
      <div className="text-[10px] uppercase tracking-wide opacity-60">{label}</div>
      <div className="mt-0.5 font-mono text-xs font-medium truncate">{value}</div>
    </div>
  );
}
