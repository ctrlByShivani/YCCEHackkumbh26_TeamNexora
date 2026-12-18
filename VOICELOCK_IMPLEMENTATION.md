# VoiceLock AI — Personalized Voice Isolation Implementation

**Anuvad AI (`com.anuvad.in` / `ai.anuvad.app`, v1.1.0)** introduces **VoiceLock AI**, a personalized target-speaker extraction and active-window speaker verification system designed to prioritize the primary student's voice and reject background classroom speech without degrading Indian accents, regional-language phonemes, or English STEM terminology.

---

## 1. Selected Models & Architecture Rationale

Before selecting models, we inspected ONNX input/output signatures, licensing, causal streaming delay, and CPU latency (`backend/probe_voicelock.py`, `deliverables/voicelock-model-probe.json`):

1. **Causal Target-Speaker Extraction — `Scicom-intl/voice-isolator-cpu` (`agent-10m/int8`, Apache-2.0)**:
   - Streaming causal architecture (10M INT8 weights, `enroll.onnx` 3.48 MB + `step.onnx` 12.24 MB) running in pure `onnxruntime` + `numpy` (`backend/voice_isolator_runtime.py`).
   - Processes 20 ms 16 kHz PCM frames in **~4.8–5.0 ms median CPU time** (real-time factor ~0.25x on a single CPU thread) with 10 ms STFT lookahead.
   - Includes a distilled target-conditioned presence gate (`0.9:50:0.3:1`) that outputs exact digital silence when the target speaker is absent.
   - **Important observed limitation**: While Scicom suppresses unrelated voices (e.g., `-102 dB` on female decoy/background speech) and cleans overlap, its 256-d conditioning vector alone scored `0.947` similarity on an unrelated synthetic speaker (`deliverables/voicelock-model-probe.json`) and leaked a similar-gender male background speaker (`-0.01 dB`). Therefore, **target-speaker extraction is never treated as speaker verification**.

2. **Independent Speaker Verification — `Wespeaker/wespeaker-ecapa-tdnn512-LM` (`voxceleb_ECAPA512_LM.onnx`, CC BY 4.0)**:
   - Computes 192-d L2-normalized x-vectors from Kaldi-compatible 80-bin Hamming fbank features with per-utterance cepstral mean normalization (`backend/speaker_model.py`, `kaldi_native_fbank`).
   - Separates distinct speakers reliably (`0.58–0.86` for primary speaker vs `0.07–0.23` for male/female background voices and multi-speaker babble).

3. **Why Dual-Path Verification (`max(sim_raw, sim_clean)`) Over Active Speech Windows**:
   - **Active-Speech-Only Windowing**: Leading digital zeros produced by Scicom's closed presence gate severely distort ECAPA's utterance normalization (observed similarity dropped to `0.071–0.115` when 400 ms windows included leading gated silence). `SpeakerFilter` (`backend/voicelock.py`) stores only active non-zero frames in bounded `active_raw` / `active_clean` deques (up to 1200 ms).
   - **Complementary Raw + Extracted Scoring**: Empirical testing showed that in 10 dB stationary fan noise, Scicom's 10M INT8 mask attenuated some vocal harmonics (`clean_ecapa = 0.381` vs `raw_ecapa = 0.664`), whereas in simultaneous multi-speaker overlap, raw audio degraded (`raw_ecapa = 0.495`) while Scicom's extracted output recovered the target speaker (`clean_ecapa = 0.716`). Pure background speech remained low (`0.12–0.23`) in both paths. Taking `max(sim_raw, sim_clean)` achieves robust acceptance across both noise and overlap without admitting background speakers.

---

## 2. Optional Consented Calibration & Secure Storage

- **Explicit Informed & Guardian Consent (`VoiceLockScreen.kt`, `server.py`)**:
  - Calibration requires two explicit checkboxes: consent to temporary in-memory backend calibration and confirmation that the user is 18+ or a present parent/guardian consenting for the learner.
  - WebSocket `/v1/voicelock/enroll` enforces `{"consent": true, "adult_or_guardian": true, "format": "pcm16-16000-mono"}`.
- **Quality & Anti-Overlap Screening (`voicelock.enroll`)**:
  - Captures ~8 s (7–10 s bounds) of 16 kHz mono PCM16 directly in RAM using `MediaRecorder.AudioSource.VOICE_RECOGNITION` (and `MIC_DIRECTION_TOWARDS_USER` on API 29+ where supported).
  - Rejects clipping (`> 0.8%` samples above `0.98`), insufficient active speech (`< 3.2 s`), inconsistent or multi-speaker recordings (`min pairwise ECAPA cosine < 0.45`), and poor self-extraction retention (`< 0.35`).
  - Derives an enrollment-specific threshold `clip(min_pair - 0.30, 0.36, 0.54)` rather than trusting a fixed universal score.
- **Zero Raw Audio Retention & Encrypted Local Storage (`VoiceProfileStore` in `VoiceLock.kt`)**:
  - Enrollment audio is zeroed (`fill(0)`) immediately after vector extraction in both Android and Python RAM; no enrollment file is written to disk, and Sarvam never receives the profile or enrollment recording.
  - On Android, `VoiceProfile` is serialized and encrypted with AES-256-GCM using an `AndroidKeyStore` key (`anuvad.voicelock.v1`) in `noBackupFilesDir/voicelock.enc` (excluded from cloud backup).
  - Users can recalibrate, switch between **Balanced** (default), **Strict** (`+0.06` threshold), and **Open Conversation** (disables VoiceLock filtering), adjust sensitivity (`-0.12..+0.12`), toggle VoiceLock, or delete their profile and Android Keystore key at any time (sign-out also clears the profile).
  - VoiceLock is explicitly documented as **optional speaker filtering, not biometric authentication or guaranteed isolation**.

---

## 3. Continuous Gating, Pre-Roll, and Two-Stage Interruption (`voicelock.py`, `engine.py`, `VoiceRoom.kt`)

- **300 ms Pre-Roll + Parallel Provisional STT**: On target-speaker candidate onset (2 consecutive frames = 40 ms), `SpeakerFilter` flushes a 300 ms pre-roll to `stt_stream` and `vad_stream` so word beginnings are preserved while ECAPA collects 500 ms of active speech. Provisional STT transcripts are held internally and **never emitted to the UI or LLM** unless Stage 2 confirms the speaker.
- **Two-Stage Interruption**:
  - **Stage 1 (`provisional`, ~40–80 ms)**: Emits `playback: {action: "duck"}` over LiveKit data channel, causing `VoiceRoom.kt` to mute the remote tutor track (`setVolume(0.0)`) without cancelling LLM/TTS.
  - **Stage 2 (`accepted` vs `rejected`/`unclear`)**:
    - If confirmed: increments `TurnGate`, cancels active LLM/TTS generation, clears `rtc.AudioSource`, emits `interrupt`, and commits the student turn.
    - If rejected: discards provisional transcripts, emits `playback: {action: "resume"}` (incrementing `false_interruptions`), and restores playback of the remaining tutor turn without replaying delivered audio.
- **Live UI Indicator & Recalibration Prompt**: `ClassroomScreen` surfaces only runtime-driven states (`VoiceLock active`, `Listening to you`, `Background speech filtered`, `Voice unclear · try speaking again`, and `Recalibration recommended · try a quiet room` after marginal enrollment or repeated unclear runs), with no fabricated confidence percentages.

---

## 4. Speech Accuracy & STEM Intelligence Upgrades

- **Topic-Aware STEM Keyterms (`protocol.py`)**: Expands dynamic vocabulary injection up to 50 terms within Sarvam `saaras:v4`'s 8,000-byte URL-encoded limit (`_encoded_size <= 7600`).
- **Conservative Technical Term Correction (`stem.py`)**: Normalizes unambiguous phonetic/spacing ASR errors (e.g., `kirchoff -> Kirchhoff`, `dykstra -> Dijkstra`, `eigen value -> eigenvalue`, `big o -> Big-O`) while preserving `raw_text` alongside `corrected_text` and avoiding false rewrites on real terms like `recurrence`.
- **Question Acceptance Controller (`stem.py`)**: Combines speaker verification confidence, adaptive SNR, transcript completeness/disambiguation (e.g., asking `"Did you mean Kirchhoff's Current Law or Kirchhoff's Voltage Law?"` on bare `"Kirchhoff's law"`), and provider STT confidence *only when actually supplied* (ignoring `livekit-plugins-sarvam`'s `1.0` default fallback).
- **In-Memory STEM RAG (`rag.py`)**: Cached lexical and alias retrieval over original curriculum notes; specific verified source URLs are surfaced when available. This is not semantic embedding retrieval, a complete textbook index or a blanket factual-verification guarantee.
- **Deterministic SymPy Verification (`verifier.py`)**: Safely parses math expressions through a strict Python `ast.parse` allowlist (never executing arbitrary LLM Python code) to compute arithmetic, calculus (derivatives/integrals), equations, matrix eigenvalues/determinants, physics word problems with SI dimensional checking, and `ast.parse` validation of smartboard Python code.
# Final reliability hardening

The final native build binds consent to the configured backend URL. Changing that URL requires fresh calibration consent before the profile is transmitted. Signing out deletes the device profile/key before credential cleanup. Calibration is cancelled when leaving its screen or backgrounding the app. Consent checkboxes expose labeled toggle semantics to accessibility services.

A new provisional speaker cannot inherit the previous speaker's delayed-final verification grace. Sarvam's language-probability field is not treated as ASR transcript confidence. The dashboard distinguishes rejected provisional mutes from independently labeled false interruptions.

Supported numerical questions now speak the deterministic computed result directly; the answering LLM does not rewrite those numbers. Unsupported calculation requests ask for an exact expression/units. CAS work runs off the audio event loop, with bounded expressions, powers and polynomial solving/integration. This does not establish correctness for arbitrary STEM questions.

