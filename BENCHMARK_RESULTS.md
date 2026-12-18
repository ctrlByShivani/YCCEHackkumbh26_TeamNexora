# Benchmark Results — Anuvad AI (VoiceLock AI Upgrade)

All measurements below were observed directly from runnable scripts and tests in this repository (`backend/benchmark_voicelock.py`, `backend/check_voicelock_live_room.py`, `backend/probe_voicelock.py`, `deliverables/voicelock-benchmark.json`, `deliverables/voicelock-live-room-check.json`).

**Provenance & Measurement Boundaries:**
- Multi-speaker speech benchmarks use distinct `bulbul:v4-flash` synthetic speaker voices (`soham_mr_narration`, `kabir_hi_conversational`, `shubh_en_ads`, `ishita_mr_conversational`, `nilesh_mr_conversation`, `aparna_en_edtech`, `ashwin_en_sports`), LibriTTS-R (`voicebot_decoy.npy`, CC BY 4.0), and deterministic synthetic noise/reverb/echo fixtures (seed `20261218`).
- They are **not** claimed as consented human classroom recordings.
- Server-clock timings (`time.monotonic()` / `time.perf_counter()`) are explicitly distinguished from physical acoustic loopback measurements (`audible_ttfa`, `audible_cutoff`, `stale_audio`), which remain **Not measured** until captured with an external hardware loopback microphone.

---

## 1. Baseline vs. Upgraded Summary Comparison

| Metric | Engineering Target | Baseline (Original App) | Upgraded (VoiceLock + STEM) | Evidence Source |
|---|---:|---:|---:|---|
| Primary Speaker Acceptance Rate | >= 95% | 100% (accepts everything) | **100.0% (10/10)** | `voicelock-benchmark.json` |
| Primary Speaker False Rejection Rate | <= 5% | 0% | **0.0% (0/10)** | `voicelock-benchmark.json` |
| Background Speaker False Acceptance Rate | < 5% | **100.0% (5/5)** | **0.0% (0/5)** | `voicelock-benchmark.json` |
| False Interruption Rate (BG / Echo / Babble) | Significant reduction | **100.0% (5/5)** | **0.0% (0/5)** | `voicelock-benchmark.json` |
| Stage-1 Provisional Duck Latency (digital onset) | < 300 ms cutoff target | N/A | **40.0 ms median** | `voicelock-benchmark.json` |
| Stage-2 ECAPA Confirmation Latency (digital onset) | Parallel w/ pre-roll | N/A | **680.0 ms median** | `voicelock-benchmark.json` |
| Audible Barge-In Cutoff (physical speaker) | < 300 ms | Not measured | **Not measured** (loopback required) | `EVAL_REPORT.md` |
| ED-02 10 dB Technical Term Recall (25 terms) | >= 95% | **100.0% (25/25)** | **100.0% (25/25)** (improved casing/punctuation) | `voicelock-benchmark.json` |
| ED-02 10 dB Mean WER (20 synthetic utterances) | Low WER | **2.05%** | **2.05%** | `voicelock-benchmark.json` |
| STEM Ground-Truth Accuracy (16 questions) | >= 95% | **93.75% (15/16)** (87.5% initial run) | **100.0% (16/16)** | `voicelock-benchmark.json` |
| LLM First Token Latency (server proxy) | Low latency | ~250–313 ms | **150.8 ms p50 / 763.4 ms p95** | `voicelock-benchmark.json` |
| STT Finalization Latency (server proxy) | Low latency | 109–156 ms | **125.0 ms p50** | `voicelock-benchmark.json` |
| Audible TTFA (p50 / p95) | < 900 ms / < 1500 ms | Not measured | **Not measured** (loopback required) | `EVAL_REPORT.md` |
| Stale Audio Events (physical loopback) | 0 | Not measured | **Not measured** (loopback required) | `EVAL_REPORT.md` |

---

## 2. Fifteen-Scenario Acoustic & Speaker-Mix Matrix

Measured via `backend/benchmark_voicelock.py` on Windows x64 CPU (16 logical cores, single-thread `onnxruntime` inference):

| # | Scenario | Role | Baseline Silero Starts | VoiceLock Accepted | Max ECAPA Sim | Median SNR (dB) | Stage-1 Duck (ms) | Stage-2 Confirm (ms) | Extraction p50 (ms) | Verification p50 (ms) | Notes |
|---|---|---|---:|:---:|---:|---:|---:|---:|---:|---:|---|
| 1 | Primary student, quiet room | Primary | 1 | **Yes** | 0.765 | 31.7 | 40.0 | 500.0 | 4.95 | 33.11 | Clean acceptance |
| 2 | Primary student, 10 dB fan noise | Primary | 1 | **Yes** | 0.579 | 8.0 | 240.0 | 840.0 | 4.84 | 32.92 | Adaptive SNR + `raw` path preserved speaker |
| 3a | Background female speaking (student silent) | Background | 1 | **No** | — | 2.4 | 1000.0 | — | 5.01 | — | Scicom gate suppressed; 0 STT transcripts |
| 3b | Background male speaking (student silent) | Background | 1 | **No** | 0.230 | 36.3 | 40.0 | — | 4.81 | 15.11 | Rejected by ECAPA (`0.230 < 0.45`) |
| 4 | Primary + background female simultaneous (50/50) | Primary | 1 | **Yes** | 0.683 | 22.2 | 40.0 | 1160.0 | 4.79 | 32.49 | Baseline STT lost `Kirchhoff`; **VoiceLock STT recovered `Kirchhoff`** |
| 5 | Background speaker while AI answering | BG Barge | 1 | **No** | 0.230 | 36.3 | 40.0 | — | 4.95 | 15.52 | Stage 2 rejected -> resumed without cancelling AI |
| 6 | Genuine student barge-in while AI answering | Primary Barge | 1 | **Yes** | 0.786 | 24.3 | 80.0 | 1040.0 | 5.60 | 35.50 | Cancelled AI turn cleanly |
| 7 | Quiet primary + louder background (`0.35P + 0.75BG`) | Primary | 1 | **Yes** | 0.586 | 18.3 | 40.0 | 1160.0 | 4.98 | 33.62 | Baseline transcribed BG; **VoiceLock transcribed primary** |
| 8 | Distant / reverberant primary (convolved IR) | Primary | 1 | **Yes** | 0.755 | 31.8 | 40.0 | 520.0 | 4.83 | 32.72 | Robust under room reflections |
| 9 | Marathi-English code-mixed STEM query | Primary | 1 | **Yes** | 0.786 | 24.3 | 80.0 | 1040.0 | 4.89 | 32.67 | Preserved `Newton`, `acceleration` |
| 10 | Hindi-English code-mixed STEM query | Primary | 1 | **Yes** | 0.786 | 38.4 | 20.0 | 480.0 | 4.83 | 32.65 | Preserved `Acceleration`, `velocity` |
| 11 | Difficult English technical vocabulary | Primary | 2 | **Yes** | 0.741 | 37.3 | 40.0 | 520.0 | 4.85 | 32.80 | Preserved `electromagnetic induction`, `Faraday` |
| 12 | Simulated AI loudspeaker echo only | Background | 1 | **No** | 0.196 | 28.1 | 20.0 | — | 4.81 | 15.33 | Rejected non-target echo voice |
| 13 | Multiple classroom speakers (3-voice babble) | Background | 1 | **No** | 0.179 | 25.4 | 80.0 | — | 4.79 | 15.07 | Rejected multi-speaker chatter |
| 14 | Simulated packet jitter / 100 ms dropout | Primary | 1 | **Yes** | 0.771 | 31.3 | 40.0 | 500.0 | 4.82 | 32.77 | Survived transient frame drop |

---

## 3. ED-02 Code-Mixed STEM Suite (20 Utterances, 25 Terms, 10 dB SNR)

- **Setup**: All 20 scripts from `evaluation/corpus.json` (`10 mr-IN`, `10 hi-IN`) synthesized and mixed with deterministic fan + transient classroom noise at `10.0 dB` SNR (`seed = 20261218`).
- **Results**:
  - Baseline 10 dB micro term recall: **100.0% (25/25)**
  - Dynamic keyterms raw 10 dB micro term recall: **100.0% (25/25)**
  - Dynamic keyterms + conservative correction micro term recall: **100.0% (25/25)**
  - Mean WER: **2.05%** (`0.0205`), `stt_finalization` p50: **125.0 ms**.
  - Dynamic keyterm prompting consistently improved exact canonical casing/hyphenation (e.g., `Big O` -> `Big-O`, `Velocity` -> `velocity`, `Resistance` -> `resistance`).
- **Status of official human-consented corpus**: `evaluation/corpus.json` still has `recording_consent: false` and `audio: null`; human speaker benchmark remains `NOT RUN`.

---

## 4. Independent STEM Ground-Truth Evaluation (16 Questions)

Evaluated deterministically with independent regex/numerical answer keys (never evaluated by the answering LLM):
- **Maths (5 questions)**: Derivative (`3x^2 + 2`), Integral (`x^3 + C`), Eigenvalues of `[[2,1],[1,2]]` (`1, 3`), Arithmetic `(125*16+48)/4` (`512`), Quadratic roots in Hindi (`x=2, 3`) -> **5/5 SymPy verified**, **5/5 Upgraded PASS** (Baseline missed integral/arithmetic in initial run).
- **Physics (5 questions)**: Force (`14 N`), Ohm's law (`24 V`), Kinetic energy (`25 J`), Marathi KCL conservation (`charge`), Hindi Faraday induction (`flux`/`emf`) -> **3/3 numerical SymPy verified**, **5/5 Upgraded PASS**.
- **Chemistry (3 questions)**: Oxidation electron loss, Catalyst equilibrium invariance, Marathi Gibbs spontaneity (`Delta G < 0`) -> **3/3 Upgraded PASS**.
- **Computer Science (3 questions)**: Binary search `O(log n)`, Dijkstra negative weights failure, Hindi recursion base case -> **3/3 Upgraded PASS**.
- **Totals**: **Baseline 93.75% (15/16)** (87.5% on first benchmark pass) -> **Upgraded 100.0% (16/16)**.

---

## 5. Live WebRTC Room & Hardware Resource Footprint

- **Live WebRTC Room (`backend/check_voicelock_live_room.py`)**: **PASS** (`bg_idle_ignored: true`, `primary_physics_12N: true`, `bg_during_ai_no_cancel: true`, `genuine_barge_cancelled: true`, `loud_audio_frames: 3712`, `accepted_events: 3`, `rejected_events: 3`, `false_interruptions: 1`).
- **Backend Compute & Memory**:
  - Enrollment (`8 s`): **2.51 s** CPU time.
  - Per-frame extraction (`20 ms` audio): **~4.8–5.6 ms** (RTF ~0.25, single thread).
  - Process RSS memory: **193.2 MB** -> **312.4 MB** after loading Scicom + ECAPA + Silero + SymPy + benchmark state.
- **Android Hardware (`Motorola Edge 60 Pro / ZA22355GSL`)**:
  - Cold app launch (`MainActivity`): **1056 ms**.
  - `dumpsys meminfo com.anuvad.in`: **191.3 MB PSS** at cold launch, **244.6 MB PSS** (`37.9 MB` Native Heap, `10.4 MB` Dalvik Heap) after Settings/VoiceLock/Engineering navigation.
  - Idle `dumpsys cpuinfo`: **0% user + 0% kernel**.
- **Unmeasured Hardware Scope**: Low-end 2–3 GB RAM handset soak, battery/thermal multi-hour profiling, Bluetooth SCO hardware latency, and physical acoustic loopback TTFA/cutoff remain unmeasured.
# Final native validation

The historical synthetic comparisons below are development results, not a held-out stage or production certification. Current build/test counts and source hashes are in `deliverables/FINAL_VALIDATION.json`; the primary native report is `EVAL_REPORT.md`.

The latest real RTC smoke passed background-only rejection, acceptance of the primary speaker, continued tutor generation during background speech, and genuine primary cancellation. It observed **2 rejected provisional mutes**; these are not independently labeled false interruptions. A new-candidate identity grace-period regression, transcript-confidence semantics, bounded CAS and a distinct Dykstra/Dijkstra vocabulary regression are covered by the current tests.

Real hardware audible TTFA/cutoff/stale-audio measurements remain unmeasured. Browser/headless experiments under `backend/ed02` are supplemental and do not establish APK performance. No claim of unlimited free operation or blanket 95% human accuracy is made.

