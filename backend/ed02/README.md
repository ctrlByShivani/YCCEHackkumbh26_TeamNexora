# ED-02 voice engine (Anuvad)

A full-duplex vernacular voice STEM tutor: live WebSocket audio, early VAD events, mid-sentence
barge-in, live keyterm injection and a telemetry HUD. It replaces the LiveKit/Android path for the
ED-02 stage demo. The old `backend/server.py` and the Android app are untouched.

```
Browser (Chrome/Edge)                     Python engine (this package)                 Sarvam cloud
 AudioWorklet: mic 16 kHz + player  ──WS──► Silero VAD endpointer (local, 32 ms) 
 (one clock, turn fence, ref level)         ├─ speech_start ─► barge: pause → confirm → cut
 HUD: TTFA, cutoff, VAD, language           ├─ soft end 200 ms ─► close STT segment ───────► saaras:v4 realtime (manual endpointing, keyterms)
                                            ├─ final ─► early generation (audio held) ─────► sarvam-105b stream (hedged) ─► bulbul:v4-flash (pre-warmed WS)
                                            └─ vad.speech_end ─► release audio ◄──────────── 
```

## Run
```powershell
cd backend
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m ed02          # then open http://127.0.0.1:8765
```
Or `.\run_ed02.ps1` from the repo root (creates the venv, installs, copies `.env.example` to `.env`).
`backend\run_ed02_server.ps1` starts/restarts the engine detached and records its PID.

### Providers and free fallbacks
Keys go in `backend/.env` (see `.env.example`). The engine picks the best configured provider per
component and degrades **live, mid-turn**, without ending the session; the HUD chips turn amber and
name the reason.

| Component | Primary | Free fallback chain | Switch trigger |
|---|---|---|---|
| STT | Sarvam `saaras:v4` realtime (keyterms via `config.update`) | Groq-hosted `whisper-large-v3-turbo` (free, 100 requests/day, ~1 s) -> Gemini `3.1-flash-lite` transcription (free, best on noisy code-mix, ~2 s) -> Faster-Whisper `small` (local, unlimited, weak at 10 dB). Hosted tiers return finals only; partials come from the local model | connect failure, repeated refusals, credit/quota error |
| LLM | Sarvam `sarvam-105b` (hedged) | Groq `qwen/qwen3.8-27b` (~0.6 s) -> `openai/gpt-oss-20b` -> Gemini `3.1-flash-lite` (~0.8 s) -> `3.5-flash-lite` -> local OpenAI-compatible server (`ED02_LOCAL_LLM_URL`, see `run_local_llm.ps1`) | any error; 401/402/403 parks an endpoint for 10 min, 429 parks that model for 30 s |
| TTS | Sarvam `bulbul:v4-flash` (pre-warmed sockets) | Edge neural voices (free, ~1 s) -> browser `speechSynthesis` (offline) | open/send/stream failure, or no audio within 2.5 s |

With no `SARVAM_API_KEY` at all, the engine runs on Groq/Gemini STT + Groq Qwen + Edge; with no key at all, on local Whisper + a local GGUF model + Edge/browser speech. A session that was pushed to a fallback voice retries its primary after 45 s. Pin a provider
with `ED02_STT`, `ED02_LLM`, `ED02_TTS` (e.g. `ED02_TTS=edge`) to demo a fallback deliberately.
`/health` lists the chain; the `ready` event and every `turn_metrics` carry the provider in use.

## Measure
```powershell
.venv\Scripts\python.exe -m ed02.suite     # 20 utterances, 10 dB classroom noise, 10 barge-ins, keyterm ablation
.venv\Scripts\python.exe -m ed02.report    # writes ../EVAL_REPORT.md from the newest results
.venv\Scripts\python.exe -m pytest ed02/tests -q   # offline tests (no provider calls)
```
To test on human speech, put 16 kHz mono recordings named `u01.wav` … `u20.wav` in `ed02/data/human/`
and run the suite with `--human`. `--echo-db -12` simulates weak echo cancellation.

## Files
| File | Role |
|---|---|
| `vad.py` | Silero ONNX + endpointer: soft/hard end, adaptive hang-over, background-median noise gate, double-talk echo gate |
| `session.py` | Turn state machine: early generation, audio release at `vad.speech_end`, barge pause/confirm/cut, turn fence, metrics |
| `providers.py` | Raw Sarvam clients: realtime STT (manual endpointing, `config.update` keyterms), TTS socket pool, hedged streaming LLM over the endpoint chain |
| `local_stt.py`, `tts_fallback.py` | Free fallbacks: Faster-Whisper STT adapter (same interface as the Sarvam client), Edge neural TTS stream + pool |
| `textproc.py` | Language ID for code-mixed text, markdown-free spoken text, TTS chunking, strict term recall |
| `companion.py` | Formula/code card generated in parallel and validated (SymPy, `ast.parse`) |
| `web/` | Browser client: duplex AudioWorklet, HUD, keyterm panel, metrics export |
| `suite.py`, `fixtures.py`, `report.py` | Reproducible stress suite, fixtures, EVAL_REPORT generator |
