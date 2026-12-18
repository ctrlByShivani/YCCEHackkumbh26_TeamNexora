# Tutor AI — Verification & Test Report

**Verification Environment:** Windows 11 · Node.js v24.7.0 · npm 10.8.1  
**Credentials Configured:** `.env` with `GEMINI_API_KEY` (`gemini-live-1`) and `GROQ_API_KEY` (`openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `whisper-large-v3-turbo`)

## 1. Automated Verification Results (Observed After Final Code Edit)

### TypeScript Typechecks (`npm run typecheck`)
- `backend` (`tsc --noEmit -p tsconfig.json`): **PASS** (0 errors)
- `frontend` (`tsc -b --noEmit`): **PASS** (0 errors)

### Production Builds (`npm run build`)
- `backend` (`tsc -p tsconfig.json`): **PASS** (compiled cleanly to `backend/dist/`)
- `frontend` (`npm run sync-assets && tsc -b && vite build`): **PASS** (7.74s; synced 4 Silero VAD files and 8 ONNX Runtime files to `frontend/public/vad/`)

### Automated Test Suites (`npm test`)
- **Backend (`vitest run`):** **5 / 5 files passed, 17 / 17 tests passed**
- **Frontend (`vitest run`, jsdom):** **4 / 4 files passed, 9 / 9 tests passed** (mocked Web Audio `AudioContext` and `speechSynthesis`)

## 2. Live Credentialed API & Audio Pipeline Measurements

All live checks below were executed directly against the configured `.env` credentials on `gemini-live-1` and Groq APIs:

1. **Gemini Live Primary Engine (`gemini-live-1`):**
   - **Text-to-Native-Audio Turn (`"What is photosynthesis?"`):** Connected cleanly; **first playable audio latency: `455 ms`** (`turn_complete`, 39 audio chunks, `464,642` PCM bytes), accurate spoken transcript.
   - **Bidirectional Audio-In -> Audio-Out (`sendAudio` + `sendAudioStreamEnd`, 1.64s 16 kHz spoken audio `"What is the speed of light?"`):** Accurately transcribed student speech (`"What is the speed of light?"`) and streamed `180,480` PCM bytes of spoken physics explanation.
   - **Mid-Response Interruption + Immediate Hindi Switch:** Interrupted turn 1 after 4 audio chunks -> **0 stale chunks received after interrupt (`turn1ChunksAfterInterrupt: 0`)**, `provider_interrupted` confirmed, and Gemini Live responded fluently in Hindi (`firstAudioLatencyMs: 529 ms` on turn 2).
   - **Full-Stack Vite WebSocket Proxy E2E (`ws://localhost:5173/ws/tutor` -> `backend:8001` -> `gemini-live-1`):** `pongRttMs: 3.25 ms`, `provider_ready: gemini gemini-live-1`, streamed `24` binary PCM frames (`293,978` bytes) + transcript (`"Gravity is the invisible force..."`) and `turn_complete`.
2. **Groq Fallback Engine (`whisper-large-v3-turbo` + `openai/gpt-oss-120b`):**
   - **Calculator Tool + Streaming LLM (`"What is 15% of 240 plus 18?"`):** **TTFT `717 ms`**, invoked `calculate_math("15% of 240 + 18") -> 54 (grounded: true)`, streamed 2 TTS phrase chunks, and parsed real Groq quota headers (`remainingRequests: 98/100`, `remainingTokens: 6056/8000`).
   - **Audio STT + LLM Pipeline (`12.48 s` 16 kHz spoken PCM WAV):** `whisper-large-v3-turbo` STT completed in `3271 ms`, LLM **TTFT `561 ms`**, streamed response cleanly.
   - **Marathi (`mr`) Spoken-First Formatting:** Responded in natural Devanagari Marathi (`"न्यूटनचा दुसरा नियम..."`) with plain conversational math phrasing (`F = m × a`) and zero Markdown/LaTeX artifacts.

## 3. Remaining Physical Hardware / Long-Soak Checks

- **Room Noise, Acoustic Echo & Live Browser Mic Calibration (Tests 3, 4, 5, 6):** Browser DSP (`AudioWorklet`, RNNoise WASM, Silero VAD v5, adaptive endpointing, ECAPA-TDNN Fbank features) is built, compiled, and unit-tested; final tuning against physical laptop speakers/microphone in a real noisy room should be verified interactively in Chrome/Edge.
- **20-Minute Continuous Session Soak (Test 11):** `contextWindowCompression`, `sessionResumption`, `GoAway` reconnect, and 95s inactivity heartbeat are implemented; a full 20-minute wall-clock soak test was not run in this automated session.
