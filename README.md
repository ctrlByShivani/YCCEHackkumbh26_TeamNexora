# Tutor AI — Real-Time Full-Duplex Voice AI Tutor

A conversational AI Tutor using local **Ollama** (`lfm3:1.7b`) as its default text-generation engine, browser **Whisper tiny ONNX** for on-device speech recognition, and local **Kokoro 82M ONNX** / browser `speechSynthesis` for speech output. Ollama streams text responses; the browser transcribes microphone audio locally and sends only the resulting text to the backend. Gemini Live and Groq chat remain optional legacy cloud provider modes.

> **Important Privacy & Cloud Processing Disclosure:**
> In Ollama Local mode, prompts are sent to the configured Ollama server (default `http://127.0.0.1:11434`). Microphone audio is processed in the browser by Whisper and is not uploaded; the Whisper model files download from Hugging Face on first use and are cached by the browser. Selecting Gemini or Groq sends requests to those hosted providers. Avoid sending sensitive personal information to a hosted provider.

---

## Configured Models and Local Components

Ollama checks local availability and model installation through `/api/tags`. Native tool calling is not enabled or assumed.

| Role | Provider | Model ID | Notes |
|---|---|---|---|
| Default text generation | Local Ollama `/api/chat` | `lfm3:1.7b` (configurable via `OLLAMA_MODEL`) | Streaming text; model must be installed in the local Ollama server |
| Local speech recognition | Browser ONNX Worker | `onnx-community/whisper-tiny` (`q8`) | Runs in the browser; downloads and caches model files on first use; sends recognized text to the local backend |
| Legacy native audio provider | Google Gemini Live API | `gemini-live-1` | Available only through the legacy provider mode |
| Optional hosted STT | Groq | `whisper-large-v3-turbo` | Used only by legacy Groq mode; Ollama Local uses browser Whisper instead |
| Legacy hosted LLM | Groq | `openai/gpt-oss-120b` / `openai/gpt-oss-20b` | Retained for the legacy Groq provider; not used by Ollama mode |
| Local speech output | Local ONNX (Browser WASM Worker) | `onnx-community/Kokoro-82M-v1.0-ONNX` (`q8`) | English local CPU synthesis via `kokoro-js` |
| Secondary Multilingual TTS | Browser Web Speech API | System `speechSynthesis` voices | English, Hindi (`hi-IN`), Marathi (`mr-IN`), Hinglish (`en-IN`/`hi-IN`); displays clear text-only notice if a requested Indic voice is not installed |
| Voice Activity Detection | Local ONNX (Browser WASM Worker) | `silero_vad_v5.onnx` (`@ricky0123/vad-web`) | Runs on cleaned post-RNNoise / post-Noise-Gate 16 kHz 512-sample (32 ms) frames |
| Noise Suppression | Local WASM (`AudioWorklet`) | `@timephy/rnnoise-wasm` | 48 kHz 480-sample (10 ms) frame denoising |
| Optional Voice Lock | Local ONNX (Browser WASM Worker) | `Wespeaker/wespeaker-voxceleb-ecapa-tdnn512` | Lazy-loaded 80-bin CMVN Fbank + 192-dim ECAPA-TDNN cosine similarity; raw audio is never saved |

---

## Quick Start (Windows)

### Prerequisites
- **Node.js 20+** (verified on Node.js v24.7.0, npm 10.8.1)
- **Windows 10/11** (16 GB RAM recommended; no GPU required)
- **Ollama** running locally with the configured model installed (for example, `ollama pull lfm3:1.7b`)
- Internet access on first browser launch to download the Whisper tiny and Kokoro model files; inference and microphone processing run locally after download
- Free-tier API keys:
  - Groq key (`GROQ_API_KEY`) only for the separate STT integration or legacy Groq mode
  - Gemini key only if using the legacy Gemini mode

### 1. Setup
Run `setup.bat` (installs dependencies for `backend` and `frontend`, copies local Silero VAD `.onnx` and `onnxruntime-web` `.wasm` assets into `frontend/public/vad/`, and creates `.env` from `.env.example`):

```bat
setup.bat
```

### 2. Configure API Keys
Edit `.env` at the repository root:

```env
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=lfm3:1.7b

GROQ_API_KEY=your_groq_api_key
GROQ_LLM_MODEL=openai/gpt-oss-120b
GROQ_FALLBACK_MODEL=openai/gpt-oss-20b
GROQ_STT_MODEL=whisper-large-v3-turbo

GEMINI_API_KEY=
GEMINI_LIVE_MODEL=gemini-live-1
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
5. **Local Tutor (`OllamaProvider.ts`)**:
   - Ollama is the default text-generation provider. It streams text through transcript and `tts_chunk` events, reuses `ConversationService`, and aborts active HTTP streams on interruption. The local calculator and curriculum retrieval tools are available through Ollama tool calls.
   - Gemini Live and Groq chat remain explicit legacy modes. Ollama-only mode does not fall back to either hosted LLM.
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
