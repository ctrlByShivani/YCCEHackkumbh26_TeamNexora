# Real-Time Audio Pipeline — Anuvad AI (VoiceLock AI)

This document details the end-to-end full-duplex audio pipeline across the native Android client (`ai.anuvad.app`) and the persistent Python voice engine (`backend/`).

## 1. End-to-End Architecture

```mermaid
flowchart LR
  Mic["Android communication microphone (device sample rate)"] --> WebRTC["WebRTC JavaAudioDeviceModule (Software AEC + Single Software NS + AGC + HPF)"]
  WebRTC -->|"Opus RTP (Full-Duplex)"| LK["LiveKit SFU Room"]
  LK -->|"20 ms PCM16 Frames (16 kHz mono)"| Echo["Playback-reference guard; preserve frame clock"]
  Echo --> Scicom["Scicom agent-10m INT8 ONNX (Target-Speaker Extraction, 10 ms lookahead)"]
  Scicom -->|"Extracted 20 ms y + Presence Gate + Adaptive Noise Floor"| Stage1{"Stage 1 Provisional Gate (40 ms onset)"}
  Stage1 -->|"playback: duck"| AndroidVol["Android Remote Track Provisional Mute (< 200 ms target)"]
  Stage1 -->|"Bounded 300 ms Pre-Roll + Streaming y"| VAD["Silero VAD (100 ms min speech, 0.60 start)"]
  Stage1 -->|"Bounded 300 ms Pre-Roll + Streaming y"| STT["Sarvam saaras:v4 Realtime STT (codemix + <=50 dynamic keyterms)"]
  Scicom -->|"Active Speech Only (400-1200 ms raw & clean)"| ECAPA["WeSpeaker ECAPA-TDNN512-LM (192-d Cosine Verification)"]
  ECAPA -->|"Accept"| Commit["Stage 2 Confirm: SpeechStart + Cancel Old Turn + Commit STT"]
  ECAPA -->|"Reject / Unclear"| Resume["playback: resume + Discard Provisional STT + Incr False Interrupts"]
  Commit --> AcceptCtrl["Question Acceptance Controller + Technical Term Correction"]
  AcceptCtrl -->|"Accept"| STEM["Cached In-Memory STEM RAG + SymPy Verifier"]
  STEM --> LLM["Sarvam gemma4 / sarvam-105b fallback + Parallel Smartboard AST Check"]
  LLM --> TTS["Sarvam bulbul:v4-flash Pooled Streaming TTS (16 kHz linear16)"]
  TTS -->|"Turn-Fenced AudioSource"| LK
```

## 2. Android Capture & Acoustic Processing (`VoiceLock.kt`, `VoiceRoom.kt`)

1. **Audio Routing & Focus (`AudioSwitchHandler`)**:
   - Configures `AudioManager.MODE_IN_COMMUNICATION` and `AUDIOFOCUS_GAIN` (`USAGE_VOICE_COMMUNICATION`).
   - Automatically releases the LiveKit room and microphone track on session end, backgrounding (`MainActivity.onStop`), audio focus loss (`focus < 0`), or `ViewModel.onCleared()`.
   - Device discovery works both inside an active classroom (`AudioSwitchHandler.availableAudioDevices`) and offline in Settings (`AudioManager.getDevices(AudioManager.GET_DEVICES_OUTPUTS)`), prioritizing connected Bluetooth/Wired headsets over internal Speakerphone/Earpiece unless explicitly overridden.
2. **Acoustic Echo Cancellation & Single-Stage Noise Suppression**:
   - `LocalAudioTrackOptions` configures WebRTC `echoCancellation = true`, `noiseSuppression = (noiseMode != "off")`, `autoGainControl = true`, `highPassFilter = true`, and `typingNoiseDetection = true`.
   - `JavaAudioDeviceModule` sets `setUseHardwareNoiseSuppressor(false)` so OEM hardware NS and WebRTC software NS do not stack and degrade Indian accents or regional-language phonemes.
   - Version 1.1.2 also sets `setUseHardwareAcousticEchoCanceler(false)` after handset self-echo feedback. Bounded PCM correlation runs on a background worker; it is a detector, not another AEC processor. Native clause flushing and the reused persistent Sarvam socket pool are documented in `docs/ECHO_FIX.md`.
3. **Directional Microphone Preference (`VoiceLock.kt`)**:
   - During calibration (`AudioRecord` with `MediaRecorder.AudioSource.VOICE_RECOGNITION`, 16 kHz mono PCM16), devices running Android 10+ (API 29+) request `MicrophoneDirection.MIC_DIRECTION_TOWARDS_USER` inside a safe capability guard, without assuming every smartphone exposes multiple independently addressable mics.

## 3. Backend Target-Speaker Extraction & Verification (`voicelock.py`, `speaker_model.py`, `voice_isolator_runtime.py`)

All audio processing runs on a dedicated single-thread `ThreadPoolExecutor` (`voicelock`) per active session with bounded deques (`preroll` 300 ms, `active_raw`/`active_clean` max 1200 ms) and zero disk persistence:

1. **Target-Speaker Extraction (`Scicom agent-10m int8`)**:
   - Conditioned by the user's 256-d enrollment vector (`enroll.onnx`) computed once at calibration.
   - Runs causally frame-by-frame (`step.onnx`) on 20 ms chunks (`320` samples) with 10 ms STFT lookahead and a distilled presence gate (`theta=0.9, hold=50, theta_off=0.3, keep_db=1`).
   - Produces attenuated/cleaned target speech `y` (digital zeros when the presence gate is closed).
2. **Adaptive Noise-Floor & Near-Field Telemetry**:
   - Tracks an adaptive noise-floor power estimate (`noise_power`) with fast downward release (`alpha=0.15`) and slow upward adaptation (`alpha=0.015`) during non-candidate frames.
   - Estimates per-frame SNR (`estimated_snr_db`) and extraction retention (`retention_db`) rather than relying on fixed dB thresholds or claiming single-microphone distance measurement.
3. **Active-Speech ECAPA Verification (`WeSpeaker voxceleb_ECAPA512_LM.onnx`)**:
   - Computes Kaldi-compatible 80-bin Hamming fbank + per-utterance CMN (`kaldi_native_fbank`) over **active speech frames only** (`active_raw` and `active_clean` — never leading gated digital zeros, which degrade cosine similarity down to ~0.07–0.11).
   - Takes `max(cosine(ref, ECAPA(raw_active)), cosine(ref, ECAPA(clean_active)))` so noisy solo speech leverages unattenuated speaker timbre in `raw_active` while simultaneous multi-speaker overlap leverages background-suppressed speech in `clean_active`.
   - Applies smoothed confidence (`0.65 * score + 0.35 * smoothed`), hysteresis (`bad >= 2` or clearly impostor `< eff_th - 0.10`), and short-window speaker continuity (`-0.04` threshold margin for 6 s after a strong verified turn).

## 4. Two-Stage Interruption Engine (`voicelock.py`, `engine.py`, `VoiceRoom.kt`)

- **Stage 1 (Fast Provisional Mute / Duck)**:
  - After 2 consecutive candidate frames (`40 ms`) from Scicom's target-conditioned gate above the adaptive noise floor, `SpeakerFilter` emits `transition='provisional'` and flushes the bounded `300 ms` pre-roll to `stt_stream` and `vad_stream` internally.
  - If the tutor is actively answering, `VoiceEngine` immediately sends `playback: {action: "duck"}` over the reliable LiveKit data channel, and Android mutes the remote audio track (`setVolume(0.0)`), without cancelling LLM/TTS yet.
- **Stage 2 (Confirmation or Safe Resume)**:
  - Once active speech reaches `500 ms` (25 frames) — or earlier completion at `400 ms+` — ECAPA scores the speaker.
  - **Confirmed (`accepted`)**: `VoiceEngine.speech_start()` increments `TurnGate`, cancels active LLM/TTS tasks, clears `rtc.AudioSource` queue, emits `interrupt`, and commits provisional/subsequent STT transcripts.
  - **Rejected (`rejected` / `unclear`)**: Provisional transcripts are discarded, `VoiceEngine` emits `playback: {action: "resume"}` (incrementing `false_interruptions`), and Android unmutes the ongoing tutor response without replaying delivered audio or generating a bogus answer.

## 5. Turn Fence & Anti-Stale-Audio Guarantees

- Every server packet and audio frame carries a monotonic `turn_id` and `sequence` validated by `TurnGate` on the backend and `reduce()` + `minResumeTurn` on Android.
- `VoiceRoom.kt` refuses to unmute remote audio for any `turn_id < minResumeTurn`.
- `VoiceEngine.visual()` runs asynchronously off the TTS path, waits for `audio_started`, verifies Python syntax (`ast.parse`) and formula sanity (`SymPy`), and drops output if `turn_id` has been invalidated.
# Final runtime notes

The existing native LiveKit/WebRTC AEC and playback reference remain in use. No additional Android noise suppression stack was layered over it. Model execution and bounded CAS/retrieval work are off the audio event loop.

The Windows supervisor now prefers one attached physical phone when emulators are also running. It supervises the actual uvicorn interpreter rather than the Windows virtualenv launcher, writes status atomically, and has been tested for backend restart and USB reverse repair. Multiple physical phones require `ANDROID_DEVICE_SERIAL` in the private backend configuration.

Speaker confirmation latency is separate from provisional local mute and physical audible cutoff. A provisional mute rejected by verification is counted as a rejected provisional mute; it is not automatically a ground-truth false interruption. Physical acoustic results remain unmeasured.

