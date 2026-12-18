# Tutor AI — Real-Time Full-Duplex Voice AI Tutor

A low-latency, voice-first conversational AI Tutor web application using the **Gemini Live API** (`gemini-live-1`, native bidirectional audio streaming) as the primary voice intelligence engine and **Groq API** (`whisper-large-v3-turbo` STT + `openai/gpt-oss-120b` / `openai/gpt-oss-20b` streaming LLM + local **Kokoro 82M ONNX** / browser `speechSynthesis` TTS) as an automatic free-tier fallback.

> **Important Privacy & Cloud Processing Disclosure:**
> During an active tutoring session, microphone speech audio is streamed to Google Gemini Live API or Groq API via the backend WebSocket server using your configured backend API keys. This application is **not** offline-only. Free-tier APIs may be subject to provider data-use terms; do not share sensitive personal identifiers during free-tier testing.

---

## Verified Free-Tier Models

Checked against official Google AI Studio (`ai.google.dev/gemini-api/docs/live`, `rate-limits`) and Groq (`console.groq.com/docs/models`, `rate-limits`) documentation:

| Role | Provider | Model ID | Notes |
|---|---|---|---|
| Primary Native Audio Live | Google Gemini Live API (`v1beta` `BidiGenerateContent`) | `gemini-live-1` (configurable via `GEMINI_LIVE_MODEL`; alternative `gemini-4-live`) | Free & Paid tiers, 70+ languages (English, Hindi, Marathi, Hinglish), 16 kHz PCM in / 24 kHz PCM out, Hybrid VAD + Session Resumption + Context Window Compression |
| Fallback Speech-to-Text | Groq | `whisper-large-v3-turbo` | Free tier: 10 RPM, 100 RPD, 1,800 ASH, 7,200 ASD; buffered utterance WAV upload |
| Fallback Reasoning LLM | Groq | `openai/gpt-oss-120b` | Free tier: 10 RPM, 100 RPD, 8K TPM, 200K TPD; streaming + tool calling |
| Lightweight Fallback LLM | Groq | `openai/gpt-oss-20b` | Free tier: 10 RPM, 100 RPD, 8K TPM, 200K TPD |
| Primary Local Fallback TTS | Local ONNX (Browser WASM Worker) | `onnx-community/Kokoro-82M-v1.0-ONNX` (`q8`) | English local CPU synthesis via `kokoro-js` |
| Secondary Multilingual TTS | Browser Web Speech API | System `speechSynthesis` voices | English, Hindi (`hi-IN`), Marathi (`mr-IN`), Hinglish (`en-IN`/`hi-IN`); displays clear text-only notice if a requested Indic voice is not installed |
| Voice Activity Detection | Local ONNX (Browser WASM Worker) | `silero_vad_v5.onnx` (`@ricky0123/vad-web`) | Runs on cleaned post-RNNoise / post-Noise-Gate 16 kHz 512-sample (32 ms) frames |
| Noise Suppression | Local WASM (`AudioWorklet`) | `@timephy/rnnoise-wasm` | 48 kHz 480-sample (10 ms) frame denoising |
| Optional Voice Lock | Local ONNX (Browser WASM Worker) | `Wespeaker/wespeaker-voxceleb-ecapa-tdnn512` | Lazy-loaded 80-bin CMVN Fbank + 192-dim ECAPA-TDNN cosine similarity; raw audio is never saved |

---

## Quick Start (Windows)

### Prerequisites
- **Node.js 20+** (verified on Node.js v24.7.0, npm 10.8.1)
- **Windows 10/11** (16 GB RAM recommended; no GPU required)
- Free-tier API keys:
  - Google AI Studio key (`GEMINI_API_KEY`) from [https://aistudio.google.com/](https://aistudio.google.com/)
  - Optional Groq free-tier key (`GROQ_API_KEY`) from [https://console.groq.com/](https://console.groq.com/)

### 1. Setup
Run `setup.bat` (installs dependencies for `backend` and `frontend`, copies local Silero VAD `.onnx` and `onnxruntime-web` `.wasm` assets into `frontend/public/vad/`, and creates `.env` from `.env.example`):

```bat
setup.bat
```

### 2. Configure API Keys
Edit `.env` at the repository root:

```env
GEMINI_API_KEY=your_gemini_free_tier_key
GEMINI_LIVE_MODEL=gemini-live-1

GROQ_API_KEY=your_groq_free_tier_key
GROQ_LLM_MODEL=openai/gpt-oss-120b
GROQ_FALLBACK_MODEL=openai/gpt-oss-20b
GROQ_STT_MODEL=whisper-large-v3-turbo
```

Never commit `.env`. API keys stay strictly on the Node.js backend and are never exposed to the browser bundle.

### 3. Run Application
Run `start.bat` or `npm run dev`:

```bat
start.bat
```

Expected URLs:
- **Frontend:** `http://localhost:5173`
- **Backend:** `http://localhost:8000`
- **Health check:** `http://localhost:8000/health`

---

## Key Features Implemented

1. **Full-Duplex Audio Pipeline (`AudioCapture.ts`, `capture-processor.js`, `NoiseSuppression.ts`, `VoiceActivityDetector.ts`)**:
   - Browser Acoustic Echo Cancellation (`echoCancellation: true`), configurable AGC, RNNoise WASM `AudioWorklet` (48 kHz), custom `AudioWorkletProcessor` adaptive noise gate (rolling noise floor, hysteresis, attack/release smoothing, soft clipping, 48 kHz -> 16 kHz anti-aliased resampling), and Silero VAD v5 running in a dedicated Web Worker with a 300 ms pre-roll ring buffer.
2. **Sub-500ms Client-Side Interruption (`InterruptionEngine.ts`, `AudioPlayback.ts`)**:
   - Local VAD confirms student barge-in and stops all scheduled `AudioBufferSourceNode`s, zeroes gain, clears queued chunks, cancels `speechSynthesis` & Kokoro TTS worker jobs, increments generation IDs, and marks cancelled `responseId`s immediately (< 50 ms locally) without waiting for network acknowledgment.
3. **Intelligent Sentence Completion (`EndpointDetector.ts`)**:
   - Adaptive endpointing distinguishes quick complete questions (`300-500 ms`) from incomplete clauses (`900-1100 ms`) and thinking/filler pauses like `"umm..."` (`1500 ms`), using Gemini Live Hybrid VAD (`audioStreamEnd: true`) to finalize cleanly.
4. **Educational Accuracy Engine (`Calculator.ts`, `KnowledgeRetrieval.ts`)**:
   - Safe `mathjs` expression, percentage, formula, unit conversion, simplification, and derivative evaluator (`eval`/`import`/`createUnit` disabled).
   - Local curriculum retrieval (`backend/data/knowledge-base/curriculum.json`) with prompt-injection sanitization, BM25 + optional `@huggingface/transformers` local embeddings, and explicit grounding metadata.
5. **Smart Provider Router & Quota Protection (`ProviderRouter.ts`, `QuotaManager.ts`)**:
   - Automatic fallback from Gemini Live to Groq on rate limit, quota exhaustion, auth/model errors, or disconnects, preserving conversation context (`playedText` only when interrupted), respecting `retry-after` and `x-ratelimit-*` headers, and blocking any paid model substitution.
6. **Optional Voice Lock (`SpeakerVerification.ts`, `voiceLock.worker.ts`)**:
   - Lazy-loaded ECAPA-TDNN ONNX verification using two-stage interruption (fast VAD onset followed by 1.25 s speaker verification) storing only a 192-float embedding in `localStorage`.
7. **Collapsible Developer Diagnostics (`DiagnosticsPanel.tsx`)**:
   - Real browser `performance.now()` and server monotonic measurements: RTT, VAD probability, RMS/noise floor, playback buffer duration, discarded chunk count, STT latency, TTFT, first playable audio, interruption latency, and computed p50 / p95 / max percentiles.

---

## Development Commands

```bash
npm run typecheck   # TypeScript check across backend and frontend
npm test            # Run Vitest unit & integration test suites
npm run build       # Compile backend TypeScript and build Vite production frontend
```

---

## Deployment Notes (Optional Free Tier)

- **Frontend:** Deploy `frontend/dist` (static build) to Vercel or Cloudflare Pages with `VITE_BACKEND_WS_URL=wss://<your-backend-host>/ws/tutor`.
- **Backend:** Deploy `backend/` to a Node.js host supporting persistent WebSockets (e.g., Render/Railway/Fly free tier within active limits). Set `ALLOWED_ORIGIN` to your HTTPS frontend URL and enable HTTPS/WSS. For public multi-user deployments, add authentication/session tokens in front of `/ws/tutor` to prevent free-tier API quota abuse.
