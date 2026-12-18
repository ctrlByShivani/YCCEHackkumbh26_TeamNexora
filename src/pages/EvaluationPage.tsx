import React, { useEffect, useState } from 'react';
import { Download, Play, Loader2, AlertCircle } from 'lucide-react';
import { SiteHeader } from '../components/layout/SiteHeader';
import { SiteFooter } from '../components/layout/SiteFooter';
import {
  fetchEvaluationStatus,
  startEvaluationRun,
  type EvalRunProgress,
} from '../lib/apiClient';

function downloadText(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export const EvaluationPage: React.FC = () => {
  const [seed, setSeed] = useState(2026);
  const [snrDb, setSnrDb] = useState(10);
  const [mode, setMode] = useState<'dry-run' | 'live-sarvam'>('dry-run');
  const [noiseCancellation, setNoiseCancellation] = useState<'deepfilternet' | 'none'>(
    'deepfilternet',
  );
  const [runId, setRunId] = useState<string | null>(null);
  const [progress, setProgress] = useState<EvalRunProgress | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!runId) return;
    let active = true;
    const poll = async () => {
      try {
        const res = await fetchEvaluationStatus(runId);
        if (!active) return;
        setProgress(res);
        if (res.status === 'running') {
          window.setTimeout(poll, 350);
        }
      } catch (err: unknown) {
        if (active) setErrorMsg(err instanceof Error ? err.message : 'Polling failed.');
      }
    };
    poll();
    return () => {
      active = false;
    };
  }, [runId]);

  const handleStart = async () => {
    setErrorMsg(null);
    setProgress(null);
    try {
      const { runId: newId } = await startEvaluationRun({
        seed,
        snrDb,
        mode,
        noiseCancellation,
      });
      setRunId(newId);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to start evaluation.');
    }
  };

  const summary = progress?.summary ?? null;

  const exportCsv = () => {
    if (!summary) return;
    const header = [
      'id',
      'language',
      'snrDb',
      'baselineRecall',
      'keytermsRecall',
      'ttfaMs',
      'bargeInCutoffMs',
      'staleAudioChunks',
      'passed',
      'failureReason',
    ].join(',');
    const rows = summary.results.map((r) =>
      [
        r.id,
        r.language,
        r.snrDb,
        r.baselineTermRecall,
        r.keytermsTermRecall,
        r.ttfaMs ?? 'Not measured',
        r.bargeInCutoffMs ?? 'Not measured',
        r.staleAudioChunks,
        r.passed,
        `"${(r.failureReason ?? '').replace(/"/g, '""')}"`,
      ].join(','),
    );
    downloadText(`anuvad-eval-${summary.runId}.csv`, [header, ...rows].join('\n'), 'text/csv');
  };

  return (
    <div className="min-h-screen bg-[#F5F2E9] text-[#302218]">
      <SiteHeader />
      <main id="main-content" className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="max-w-3xl">
          <span className="inline-flex rounded-full bg-[#19794B] px-3 py-1 text-xs font-bold text-[#FFFCF5]">
            Reproducible 20-Utterance STEM Stress Suite
          </span>
          <h1 className="mt-3 font-editorial text-3xl font-bold sm:text-4xl">
            Evaluation Lab (10 dB SNR + 25 STEM Keyterms)
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-[#695D52]">
            Compares baseline STT vs dynamic <code className="font-mono text-xs">saaras:v4</code>{' '}
            keyterm injection across 20 Marathi/Hindi code-mixed utterances mixed with 10 dB SNR
            classroom noise. Grounded in AI4Bharat Vistaar/IndicVoices noise methodology; unseen
            live judge audio remains separated in <code className="font-mono text-xs">/classroom</code>.
          </p>
        </div>

        {/* Controls */}
        <section className="mt-6 rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-6">
          <div className="grid gap-4 sm:grid-cols-5 sm:items-end">
            <div>
              <label htmlFor="eval-seed" className="block text-xs font-bold uppercase text-[#695D52]">
                Deterministic Seed
              </label>
              <input
                id="eval-seed"
                type="number"
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value))}
                className="mt-1.5 min-h-11 w-full rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] px-3 text-sm font-mono"
              />
            </div>

            <div>
              <label htmlFor="eval-snr" className="block text-xs font-bold uppercase text-[#695D52]">
                Classroom SNR (dB)
              </label>
              <input
                id="eval-snr"
                type="number"
                step={1}
                value={snrDb}
                onChange={(e) => setSnrDb(Number(e.target.value))}
                className="mt-1.5 min-h-11 w-full rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] px-3 text-sm font-mono"
              />
            </div>

            <div>
              <label htmlFor="eval-nc" className="block text-xs font-bold uppercase text-[#695D52]">
                Denoiser + VAD
              </label>
              <select
                id="eval-nc"
                value={noiseCancellation}
                onChange={(e) => setNoiseCancellation(e.target.value as 'deepfilternet' | 'none')}
                className="mt-1.5 min-h-11 w-full rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] px-3 text-sm"
              >
                <option value="deepfilternet">DeepFilterNet3 + Silero VAD</option>
                <option value="none">Raw Noisy + Silero VAD</option>
              </select>
            </div>

            <div>
              <label htmlFor="eval-mode" className="block text-xs font-bold uppercase text-[#695D52]">
                Run Mode
              </label>
              <select
                id="eval-mode"
                value={mode}
                onChange={(e) => setMode(e.target.value as 'dry-run' | 'live-sarvam')}
                className="mt-1.5 min-h-11 w-full rounded-2xl border border-[#DED7C9] bg-[#F5F2E9] px-3 text-sm"
              >
                <option value="dry-run">Offline DSP + VAD/Barge-in Check</option>
                <option value="live-sarvam">Live Sarvam End-to-End Suite</option>
              </select>
            </div>

            <button
              type="button"
              onClick={handleStart}
              disabled={progress?.status === 'running'}
              className="min-h-11 inline-flex items-center justify-center gap-2 rounded-2xl bg-[#B43E16] px-5 text-sm font-semibold text-[#FFFCF5] hover:bg-[#9C3512] disabled:opacity-60 cursor-pointer"
            >
              {progress?.status === 'running' ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Play className="h-4 w-4" aria-hidden="true" />
              )}
              <span>{progress?.status === 'running' ? 'Running suite…' : 'Run Evaluation'}</span>
            </button>
          </div>

          {progress && (
            <div className="mt-5">
              <div className="flex justify-between text-xs font-semibold">
                <span>
                  Status: <span className="capitalize">{progress.status}</span>
                </span>
                <span className="font-mono">
                  {progress.completed} / {progress.total} utterances
                </span>
              </div>
              <div className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-[#EFE9DA]">
                <div
                  className="h-full bg-[#19794B] transition-all duration-200"
                  style={{ width: `${(progress.completed / Math.max(1, progress.total)) * 100}%` }}
                />
              </div>
            </div>
          )}

          {errorMsg && (
            <div
              role="alert"
              className="mt-4 flex items-center gap-2 rounded-2xl border border-[#9E2A2B]/40 bg-[#9E2A2B]/10 p-3.5 text-sm text-[#7F2021]"
            >
              <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{errorMsg}</span>
            </div>
          )}
        </section>

        {summary && (
          <>
            <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-5">
                <p className="text-xs font-bold uppercase text-[#695D52]">TTFA p50 / p95</p>
                <p className="mt-2 font-editorial text-xl font-bold">
                  {summary.ttfaP50Ms !== null ? `${summary.ttfaP50Ms} ms` : 'Not measured'} /{' '}
                  {summary.ttfaP95Ms !== null ? `${summary.ttfaP95Ms} ms` : 'Not measured'}
                </p>
                <p className="mt-1 text-xs text-[#695D52]">Targets: &lt;900 / &lt;1500 ms</p>
              </div>
              <div className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-5">
                <p className="text-xs font-bold uppercase text-[#695D52]">STEM Term Recall</p>
                <p className="mt-2 font-editorial text-xl font-bold">
                  {summary.baselineTermRecallPct}% → {summary.keytermsTermRecallPct}%
                </p>
                <p className="mt-1 text-xs text-[#19794B] font-semibold">
                  Delta: +{summary.termRecallDeltaPct} pp ({summary.embeddedTermCount} terms)
                </p>
              </div>
              <div className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-5">
                <p className="text-xs font-bold uppercase text-[#695D52]">Barge-In Cutoff p50</p>
                <p className="mt-2 font-editorial text-xl font-bold">
                  {summary.bargeInP50Ms !== null ? `${summary.bargeInP50Ms} ms` : 'Not measured'}
                </p>
                <p className="mt-1 text-xs text-[#695D52]">Stale audio leaked: {summary.staleAudioTotal}</p>
              </div>
              <div className="rounded-3xl border border-[#DED7C9] bg-[#FFFCF5] p-5">
                <p className="text-xs font-bold uppercase text-[#695D52]">Denoiser + Silero VAD</p>
                <p className="mt-2 font-editorial text-lg font-bold">
                  {summary.noiseAttenP50Db !== null && summary.noiseAttenP50Db !== undefined
                    ? `${summary.noiseAttenP50Db} dB atten`
                    : 'No denoiser'}
                </p>
                <p className="mt-1 text-xs text-[#695D52]">
                  Silero VAD boundary rate: {summary.vadDetectionRatePct ?? 0}%
                </p>
              </div>
            </div>

            <div className="mt-5 flex flex-wrap gap-3">
              <button
                type="button"
                onClick={exportCsv}
                className="min-h-11 inline-flex items-center gap-2 rounded-2xl border border-[#DED7C9] bg-[#FFFCF5] px-4 text-sm font-semibold hover:bg-[#EFE9DA] cursor-pointer"
              >
                <Download className="h-4 w-4 text-[#B43E16]" aria-hidden="true" />
                <span>Export CSV</span>
              </button>
              <button
                type="button"
                onClick={() =>
                  downloadText(
                    `anuvad-eval-${summary.runId}.json`,
                    JSON.stringify(summary, null, 2),
                    'application/json',
                  )
                }
                className="min-h-11 inline-flex items-center gap-2 rounded-2xl border border-[#DED7C9] bg-[#FFFCF5] px-4 text-sm font-semibold hover:bg-[#EFE9DA] cursor-pointer"
              >
                <Download className="h-4 w-4 text-[#19794B]" aria-hidden="true" />
                <span>Export JSON</span>
              </button>
              <button
                type="button"
                onClick={() =>
                  downloadText('EVAL_REPORT.md', summary.reportMarkdown, 'text/markdown')
                }
                className="min-h-11 inline-flex items-center gap-2 rounded-2xl bg-[#33251D] px-4 text-sm font-semibold text-[#FFFCF5] cursor-pointer"
              >
                <Download className="h-4 w-4 text-[#F8CF35]" aria-hidden="true" />
                <span>Download EVAL_REPORT.md</span>
              </button>
            </div>

            <section className="mt-6 overflow-hidden rounded-3xl border border-[#DED7C9] bg-[#FFFCF5]">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[#F5F2E9] text-[#695D52]">
                    <tr>
                      <th className="px-4 py-3">ID</th>
                      <th className="px-4 py-3">Lang</th>
                      <th className="px-4 py-3">SNR</th>
                      <th className="px-4 py-3">Expected STEM Terms</th>
                      <th className="px-4 py-3">Baseline Recall</th>
                      <th className="px-4 py-3">Keyterms Recall</th>
                      <th className="px-4 py-3">TTFA</th>
                      <th className="px-4 py-3">Status / Failure</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#DED7C9]">
                    {summary.results.map((r) => (
                      <tr key={r.id}>
                        <td className="px-4 py-3 font-mono font-bold">{r.id}</td>
                        <td className="px-4 py-3 font-mono">{r.language}</td>
                        <td className="px-4 py-3 font-mono">{r.snrDb} dB</td>
                        <td className="px-4 py-3">{r.embeddedTerms.join(', ')}</td>
                        <td className="px-4 py-3 font-mono">{Math.round(r.baselineTermRecall * 100)}%</td>
                        <td className="px-4 py-3 font-mono">{Math.round(r.keytermsTermRecall * 100)}%</td>
                        <td className="px-4 py-3 font-mono">
                          {r.ttfaMs !== null ? `${r.ttfaMs} ms` : 'Not measured'}
                        </td>
                        <td className="px-4 py-3">
                          {r.passed ? (
                            <span className="font-semibold text-[#19794B]">PASS</span>
                          ) : (
                            <span className="text-[#B43E16]">{r.failureReason ?? 'FAIL'}</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </>
        )}
      </main>
      <SiteFooter />
    </div>
  );
};
