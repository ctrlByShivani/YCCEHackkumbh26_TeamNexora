# Anuvad AI — Evaluation Report (`v1.1.0` VoiceLock AI + STEM Upgrade)

App: `com.anuvad.in`, version `1.1.0` (`versionCode = 2`), min/target SDK `26/36`. Firebase project `anuvad-aii`; requested streaming models `saaras:v4`, `sarvam-105b`, `bulbul:v4-flash`. Local VoiceLock models: `Scicom-intl/voice-isolator-cpu/agent-10m/int8` (Apache-2.0) and `Wespeaker/wespeaker-ecapa-tdnn512-LM` (CC BY 4.0).

## Observed Integration & Verification Summary

| Check | Observed Result |
|---|---|
| Backend FastAPI + VoiceLock unit tests | **43 passed** (`test_backend.py`, `test_engine.py`, `test_stem.py`, `test_timings.py`, `test_stem_intelligence.py`, `test_voicelock.py`) |
| Android build, unit tests, and lint | `:app:assembleDebug`, `:app:testDebugUnitTest`, `:app:lintDebug` **PASS** |
| Live WebRTC + VoiceLock + SymPy room (`check_voicelock_live_room.py`) | **PASS** — idle background speaker ignored (`0` transcripts), primary Physics `12 N` verified, background speech during AI reply did NOT cancel generation (`false_interruptions: 1` safely resumed), genuine barge-in cancelled active turn (`3712` audio frames) |
| 15-Scenario speaker-mix suite (`benchmark_voicelock.py`) | **100.0% (10/10)** primary acceptance, **0.0% (0/5)** background/echo/babble false acceptance vs **100.0% (5/5)** baseline Silero triggers; Stage-1 duck median **40.0 ms**, Stage-2 confirm median **680.0 ms** |
| ED-02 10 dB synthetic suite (20 Marathi/Hindi scripts, 25 terms) | **100.0% (25/25)** term recall, **2.05%** mean WER, **125.0 ms** `stt_finalization` p50 |
| Independent STEM ground-truth key (16 EN/HI/MR questions) | **100.0% (16/16)** upgraded vs **93.75% (15/16)** baseline (`8/8` numerical/symbolic verified by SymPy; `llm_first_token` p50 **150.8 ms**, p95 **763.4 ms**) |
| Physical handset (`Motorola Edge 60 Pro / ZA22355GSL`) | APK installed & launched (`1056 ms` cold start); VoiceLock AI & extended Engineering UI verified; `244.6 MB` PSS after navigation, `0%` idle CPU |

## Honest Scope & Unmeasured Gaps

1. **Consented Human Classroom Corpus (`evaluation/corpus.json`)**: Still **`NOT RUN`** (`recording_consent: false`, `audio: null`). All multi-speaker and ED-02 numbers in this update come from distinct synthetic Bulbul v4 Flash speaker personas, LibriTTS-R (`CC BY 4.0`), and deterministic noise/reverb/echo fixtures; they are **not** presented as human classroom recordings.
2. **Physical Acoustic Loopback Targets**: Audible TTFA (`p50 < 900 ms`, `p95 < 1500 ms`), physical loudspeaker barge-in cutoff (`< 300 ms`), and zero audible stale audio after playback remain **`Not measured`** without an external loopback capture fixture. Server monotonic timings (`llm_first_token`, `stt_finalization`) and digital Stage-1/Stage-2 transitions are reported separately as diagnostic proxies.
3. **Hardware Matrix**: Tested on physical `Motorola Edge 60 Pro` only; low-end 2–3 GB RAM phones, multi-hour thermal/battery soak, wired/Bluetooth headset routing in live audio, and TalkBack accessibility traversal remain unverified on hardware.
4. **Local Background Server Note**: A pre-existing `uvicorn` child (`v1.0.0`) from an earlier Windows session could not be terminated from the sandboxed subshell; restarting `tools/start-local-backend.ps1` (or stopping the earlier `local_runner.py`/`uvicorn` PID) is needed so `http://127.0.0.1:8000` serves the new `v1.1.0` `/v1/voicelock/enroll` and upgraded engine routes to the USB-tethered handset (`TestClient(server.app)` already verified `v1.1.0` `voicelock_available: true`).

Evidence files: `deliverables/voicelock-benchmark.json`, `deliverables/voicelock-live-room-check.json`, `deliverables/voicelock-model-probe.json`, `deliverables/phone-v2-home.png`, `deliverables/phone-v2-voicelock.png`, `deliverables/phone-v2-engineering-dashboard.png`, `deliverables/phone-v2-classroom.png`, and `deliverables/BUILD_INFO.json`.
