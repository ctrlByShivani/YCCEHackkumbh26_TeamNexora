# Anuvad AI (अनुवाद AI)

> **Beyond Translation. Towards Understanding.**
> Sub-Second Vernacular Voice STEM Tutor built for **HackKumbh ED-02**.

Anuvad AI is a full-duplex conversational STEM tutor where Indian secondary-school and college students speak naturally in **Marathi (`mr-IN`)**, **Hindi (`hi-IN`)**, or **Indian English (`en-IN`)** mixed with English technical terminology, receive streamed spoken explanations, interrupt the tutor mid-sentence, and view synchronized KaTeX equations, code snippets, definitions, and safe SVG diagrams.

---

## Architecture Overview

```text
+-------------------------------------------------------------------------+
| React 19 + Vite + TypeScript + Tailwind + LiveKit Client SDK (Vercel)   |
|  - / (Warm editorial landing, localized EN / मराठी / हिन्दी)              |
|  - /signin (Firebase Google OAuth + operator-controlled Guest Demo)      |
|  - /classroom (WebRTC audio, Canvas RMS orb, KaTeX Smartboard, Transcript)|
|  - /engineering (Server vs Browser monotonic telemetry; "Not measured") |
|  - /evaluation (20-utterance 10 dB SNR STEM suite + CSV/JSON/MD export)  |
+------------------------------------+------------------------------------+
                                     |
          HTTPS REST (Firebase JWT)  |  Full-Duplex WebRTC + DataChannels
          /api/livekit/token         |  (anuvad.transcript / smartboard /
          /api/session/keyterms      |   control / telemetry)
                                     v
+------------------------------------+------------------------------------+
| FastAPI Control Plane & LiveKit Agents Worker (Azure VM / Docker)       |
|  - Firebase Admin SDK token check  - DeepFilterNet3 ONNX -> Silero VAD     |
|  - Room-scoped LiveKit JWT minting - Sarvam Saaras v4 STT (codemix)     |
|  - Dynamic 50-term STEM keyterms   - Sarvam 105B Conversations LLM      |
|  - In-memory RAM TelemetryRegistry - Sarvam Bulbul v4 Flash Linear16 TTS|
|  - Monotonic TurnCoordinator       - Zero raw audio storage by default  |
+-------------------------------------------------------------------------+
```

---

## Verified SDKs & Model Versions

All SDK versions and model identifiers were verified against installed packages and official docs:

| Component | Package / Version | Configured Model / Mode |
|---|---|---|
| Frontend LiveKit | `livekit-client ^2.9.9`, `@livekit/components-react ^2.9.9` | Full-duplex WebRTC + AEC/NS |
| Python Agent Core | `livekit-agents == 1.9.5`, `livekit-api == 2.0.1` | `AgentSession` + `preemptive_generation` |
| Noise Cancellation | `DeepFilterNet3` ONNX (`enc`, `erb_dec`, `df_dec` via `onnxruntime`) | Streaming `rtc.FrameProcessor` (48 kHz STFT/ERB/DF before VAD & STT) |
| VAD | `livekit-plugins-silero == 1.9.5` | Local ONNX Silero VAD (`0.08s` min speech, `0.32s` min silence) |
| Streaming STT | `livekit-plugins-sarvam == 1.9.5` (`STTRealtime`) | `saaras:v4`, `mode="codemix"`, `stream_type="fast"`, up to 50 dynamic `keyterms` |
| Reasoning LLM | `livekit-plugins-google == 1.9.5` / `livekit-plugins-sarvam == 1.9.5` | `gemini-3.5-flash-lite` (low-cost fast default) or `sarvam-105b-conversations` |
| Streaming TTS | `livekit-plugins-sarvam == 1.9.5` (`TTS`) | `bulbul:v4-flash`, `linear16` 24 kHz (`ishita_mr_conversational`, `ishita_hi_edtech`, `aparna_en_edtech`) |
| Auth & Control API | `fastapi == 0.168.3`, `firebase-admin == 7.8.0` | Firebase Google OAuth + Admin ID token check |

---

## Local Development Setup

### 1. Frontend
```bash
cp .env.example .env
npm install
npm run dev
```

### 2. Backend & LiveKit Agent Worker
```bash
cd backend
cp .env.example .env
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt

# Terminal 1 — FastAPI control plane & telemetry API:
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Terminal 2 — Persistent LiveKit voice agent worker:
python -m agent.worker dev
```

---

## Verification, Tests & Reproducible Evaluation

```bash
# Frontend strict check, lint, unit tests, and production bundle
npm run typecheck
npm run lint
npm run test
npm run build

# Backend lint and unit/security tests
cd backend
.\.venv\Scripts\ruff check app agent eval tests
.\.venv\Scripts\pytest -v

# Reproducible 20-utterance 10 dB SNR STEM suite
.\.venv\Scripts\python -m eval.suite --seed 2026 --snr-db 10.0 --mode dry-run --out ..\EVAL_REPORT.md
# With live SARVAM_API_KEY configured:
.\.venv\Scripts\python -m eval.suite --seed 2026 --snr-db 10.0 --mode live-sarvam --out ..\EVAL_REPORT.md
```

---

## Assets & Provenance

All hero and feature portraits under [`public/images/`](public/images/manifest.json) are original AI-generated portraits processed locally into metadata-stripped WebP (`40–46 KB` hero cutouts, `24–38 KB` feature portraits) with `480w` responsive variants. All STEM doodles and brand marks are inline accessible SVGs.

---

## Deployment & Operations

See [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) for:
- Static frontend deployment on Vercel (`vercel.json` SPA rewrites & security headers)
- Azure VM Docker Compose (`docker-compose.yml` + `deploy/Caddyfile` TLS reverse proxy)
- LiveKit Cloud region benchmarking, Firebase OAuth setup, Sarvam configuration, and smoke tests.

---

## Implementation Status & Honest Blockers

- **Implemented & Verified:** Complete landing page (`/`), auth flow (`/signin`), protected voice classroom UI (`/classroom`), KaTeX/code/SVG smartboard, monotonic turn-ID coordinator, live telemetry dashboard (`/engineering`), 20-utterance 10 dB SNR STEM evaluation lab (`/evaluation`), Docker/Vercel deployment templates, frontend tests, and backend pytest/ruff checks.
- **Live Cloud Providers:** Configured for LiveKit Cloud, Firebase Auth (`anuvad-aii`), Sarvam AI (`saaras:v4`, `bulbul:v4-flash`), and low-cost Gemini (`gemini-3.5-flash-lite`). See [`EVAL_REPORT.md`](EVAL_REPORT.md) for measured results from the latest live benchmark run.
