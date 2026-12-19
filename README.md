# Anuvad AI · अनुवाद AI

## ED-02 · Sub-second vernacular voice STEM engine

The native Android APK below is the primary application. Supplemental browser experiments are in
[`backend/ed02/`](backend/ed02/README.md); their report is
[`docs/ED02_EXPERIMENT_REPORT.md`](docs/ED02_EXPERIMENT_REPORT.md).
Browser fallback providers and browser timings are not native APK features or measurements.
`run_ed02.ps1 -Suite` writes the supplemental report; the root [EVAL_REPORT.md](EVAL_REPORT.md)
records native validation and remaining ED-02 gates. Keep credentials in the private `backend/.env`.

---

## Android app (`v1.1.2` — VoiceLock AI Edition)

The **native Android app** is the primary deliverable: `deliverables/AnuvadAI-VoiceLock.apk`. Start its local backend with `.\tools\start-local-backend.ps1`. ED-02 requirement mapping is in [docs/ED02_REQUIREMENTS.md](docs/ED02_REQUIREMENTS.md). Separate web experiments under `backend/ed02/` do not establish APK performance; their previous report is preserved in [docs/ED02_EXPERIMENT_REPORT.md](docs/ED02_EXPERIMENT_REPORT.md).

**Status:** installable, tested engineering build. Native physical TTFA/cutoff, held-out human accuracy and production deployment gates remain pending. Current cloud speech is metered after free credits; see [cost and release status](docs/COST_AND_RELEASE_STATUS.md). No new API key or paid subscription was added for the Android upgrade.

**Beyond Translation. Towards Understanding.** Native Kotlin / Jetpack Compose STEM voice tutor with a continuous Python streaming engine (`saaras:v4`, `sarvam-105b`, `bulbul:v4-flash`), **VoiceLock AI** personalized target-speaker extraction + ECAPA verification, in-memory STEM RAG, and deterministic SymPy verification.

The 1.1.1 interruption regression changes are described in [docs/BARGE_IN_FIX.md](docs/BARGE_IN_FIX.md). The 1.1.2 self-echo correction is described in [docs/ECHO_FIX.md](docs/ECHO_FIX.md). Handset feedback is still required; synthetic passes are not a production certification.

The APK uses Firebase package **`com.anuvad.in`** (`versionName = 1.1.2`, `versionCode = 4`) in project `anuvad-aii`. The final deliverable APK is packaged at **`deliverables/AnuvadAI-VoiceLock.apk`**.

## VoiceLock AI and STEM Intelligence

- **VoiceLock AI (`backend/voicelock.py`, `backend/speaker_model.py`, `android/.../VoiceLock.kt`, `VoiceLockScreen.kt`)**:
  - Optional ~8-second voice calibration requiring explicit informed consent + 18+/guardian consent; rejects clipping, silence, and inconsistent/overlapping calibration samples.
  - Causal target-speaker extraction (`Scicom-intl/voice-isolator-cpu/agent-10m/int8`, Apache-2.0) paired with independent active-speech verification (`Wespeaker/wespeaker-ecapa-tdnn512-LM`, CC BY 4.0) and adaptive noise-floor SNR estimation.
  - Encrypted on-device profile storage (`AndroidKeyStore` AES-GCM in `noBackupFilesDir/voicelock.enc`); zero raw audio persisted on Android or backend.
  - Modes: **Balanced** (default), **Strict**, and **Open Conversation**, plus sensitivity adjustment, recalibration, profile deletion, and live runtime state badges (`VoiceLock active`, `Listening to you`, `Background speech filtered`, `Voice unclear`, `Recalibration recommended`).
- **Two-Stage Interruption Engine (`voicelock.py`, `engine.py`, `VoiceRoom.kt`)**:
  - Stage 1 ducks/mutes remote tutor playback on target-conditioned candidate onset (`40 ms` median digital onset) while streaming a bounded `300 ms` pre-roll internally to STT/VAD.
  - Stage 2 either confirms interruption (cancels LLM/TTS, clears `AudioSource`, advances `TurnGate`) or resumes ongoing playback (`playback: resume`, incrementing `false_interruptions`) without generating an answer for rejected background speech.
- **STEM Intelligence (`backend/rag.py`, `backend/verifier.py`, `backend/stem.py`, `backend/protocol.py`)**:
  - Dynamic topic-aware STEM keyterm injection (up to 50 terms within Sarvam's 8 KB URL limit) + conservative phonetic/ASR technical-term correction preserving both `raw_text` and `corrected_text`.
  - Question Acceptance Controller combining speaker verification, adaptive SNR, transcript completeness, ambiguity clarification (e.g., KCL vs KVL), and non-fabricated provider confidence.
  - Cached lexical educational retrieval with verified source links where available, plus bounded AST-allowlisted **SymPy** calculation/SI-unit checks and safe Python syntax parsing. Supported numerical results are spoken directly from the calculator; arbitrary calculations are not claimed as verified.
- **Extended Engineering Telemetry (`Diagnostics.kt`)**: Surfaces VoiceLock state, speaker similarity & threshold, speaker verification latency, target extraction latency, estimated SNR, accepted/rejected speech counts, false interruptions, and target vs measured boundaries.

See [`VOICELOCK_IMPLEMENTATION.md`](VOICELOCK_IMPLEMENTATION.md), [`AUDIO_PIPELINE.md`](AUDIO_PIPELINE.md), [`BENCHMARK_RESULTS.md`](BENCHMARK_RESULTS.md), [`EVAL_REPORT.md`](EVAL_REPORT.md), and [`MODEL_LICENSES.md`](MODEL_LICENSES.md) for full details.

## Quick Start on Windows

```powershell
# 1. Fetch pinned ONNX models (already present in backend/models/ if cloned locally)
backend\.venv\Scripts\python.exe tools\fetch_voicelock_models.py

# 2. Run backend unit & integration tests
backend\.venv\Scripts\python.exe -m pytest backend -q

# 3. Start/restart the private local backend (http://127.0.0.1:8000) & USB ADB bridge
.\tools\start-local-backend.ps1

# 4. Build, test, lint, and install the Android APK
Set-Location 'D:\ANUVAD AI\android'
$env:JAVA_HOME = 'C:\Program Files\Java\jdk-21'
.\gradlew.bat :app:assembleDebug :app:testDebugUnitTest :app:lintDebug
adb install -r '..\deliverables\AnuvadAI-VoiceLock.apk'
```

## Reproducible VoiceLock & STEM Benchmarks

```powershell
# Real-provider LiveKit WebRTC + VoiceLock + SymPy smoke test
backend\.venv\Scripts\python.exe backend\check_voicelock_live_room.py

# Full 15-scenario acoustic mix + ED-02 10 dB 20-utterance + 16-question STEM ground-truth benchmark
backend\.venv\Scripts\python.exe backend\benchmark_voicelock.py
```

For consented human classroom evaluations (`evaluation/corpus.json`), follow `evaluation/README.md`:

```powershell
Set-Location 'D:\ANUVAD AI\backend'
.\.venv\Scripts\python.exe evaluate.py --manifest ../evaluation/corpus.json --output ../deliverables/evaluation
```

## Security & Privacy

- `SARVAM_API_KEY`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, and Firebase Admin credentials stay strictly on the backend (`backend/.env`, `backend/.secrets/`), never inside `deliverables/AnuvadAI-VoiceLock.apk`.
- Speaker embeddings require explicit adult/guardian consent, are encrypted locally with `AndroidKeyStore`, are transmitted in-memory only when VoiceLock is enabled, and are never forwarded to Sarvam or used for biometric authentication/surveillance.
