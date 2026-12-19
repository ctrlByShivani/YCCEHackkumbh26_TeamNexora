# Anuvad AI — EVAL_REPORT

**Voice acceptance: NOT RUN. No latency or accuracy targets are claimed.**

Build: Android/backend 1.0.0, `ai.anuvad.app`, min SDK 26 / target 36. Debug universal APK; SHA-256 `d6e6b7670d38acbd86c825fe4088a7762f54a1ad5d32fd79d3f20eeb88a54690`. Workspace had no existing source/backend or Git commit. Host: Windows 11, AMD64, Python 3.12.10, installed JDK 21 / Gradle 8.13. Tested client: BalMitra_QA36, Android 16 / API 36, x86_64 emulator with software graphics and 2 GiB configured RAM. Provider region: unconfigured. Models explicitly configured: Saaras v4, Sarvam 105B, Bulbul v4 Flash.

| Gate | Target | Actual result |
|---|---|---|
| Audible TTFA | p50 <900 ms; p95 <1500 ms, 20 utterances | NOT RUN; 0 acoustic samples |
| Barge-in to actual silence | <300 ms; zero stale audio | NOT RUN; 0 acoustic samples |
| Raw English STEM term recall | 25 terms, paired hints on/off | NOT RUN; no licensed/consented recordings supplied |
| Classroom noise / false triggers | 10 dB SNR, echo/noise labels | NOT RUN; no real noise recording supplied |
| Build, unit, lint, emulator UI | Build/install; tests pass | PASS: 12 Android unit, 5 device, 25 backend tests; lint 0 errors / 47 warnings |
| Debug process-cold startup to auth | Diagnostic only | n=5, nearest-rank p50 2677 ms, p95 2939 ms |
| Idle debug memory | Diagnostic only | TOTAL PSS 119553 KiB; see memory.txt |

Startup measurements retain ART/system caches, use software-rendered emulator output and are **not voice TTFA or representative-phone performance**. `gfxinfo.txt` contains too few startup frames for a 60 fps conclusion. CPU, battery, real-device streaming jank and low-RAM handset profiling are NOT RUN. No raw audio was captured for the unconfigured classroom; the microphone app-ops snapshot is included.

Reproduction: `android\gradlew.bat --offline :app:assembleDebug :app:testDebugUnitTest :app:lintDebug :app:connectedDebugAndroidTest`; `backend\.venv\Scripts\python.exe -m pytest backend -q`. See final-build.log, backend-tests.log and test-reports. Manual UI smoke covers theme/language, setup/actual local health, unknown telemetry, 320 dp + 1.5x fonts, landscape and tablet idle layout. The header was adjusted after visual inspection of the narrow layout.

The twenty original code-mixed scripts cover exactly 25 English terms but contain **no recordings**. The configured evaluator performs paired clean/noisy trials, deterministic noise mixing (seed 20261218 + utterance index, measured RMS 10 dB SNR), raw phrase recall, failures/timeouts and labeled noise-only Saaras/Silero VAD counts. Baseline/delta: unavailable until actual execution. Acoustic timestamps use one monotonic capture clock; nearest-rank percentiles, failures and capture provenance are preserved by analyze_timings.py. Server first-frame proxies never become audible TTFA. Synthetic transport, ONNX-silence and noise-mixer tests are excluded from benchmark results.

Blockers: Firebase client configuration/web OAuth ID, real HTTPS backend URL, Firebase server account, Sarvam/LiveKit credentials, consented corpus/noise and real handset/acoustic capture. No production signing key was supplied. See evaluation/manual-device-checklist.md for all live gates still requiring validation.
