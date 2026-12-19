# EVAL_REPORT.md — ED-02 Sub-second vernacular voice STEM engine

Full 20-utterance suite.

## 1. Track & team
- Track: **ED-02**, Sub-second vernacular voice STEM engine (Anuvad)
- Team: <team name and members>
- Repo + freeze commit: <public repo URL> @ `<freeze commit SHA>`
- Run: `backend\.venv\Scripts\python.exe -m ed02` (from `backend/`), open http://127.0.0.1:8765 in Chrome/Edge

## 2. Dataset & split hygiene
- Suite: `evaluation/corpus.json` — 20 original code-mixed STEM prompts (10 Marathi-English, 10 Hindi-English), 25 distinct embedded English terms.
- Audio: synthetic (Bulbul learner voices, not tutor voice); cached in `backend/ed02/data/synthetic/` (learner voices differ from the tutor voice).
  Noise: seeded classroom mix (5-talker babble + 50 Hz fan hum + pink noise + desk transients) at **10 dB SNR**; residual tutor echo -25 dB.
- Split: this suite is the **dev** split; VAD gates/hang-overs were tuned on it only. Stage speech is the blind split and never touched tuning. No lookup tables or canned answers: every answer is generated live.
- Keyterms: one generic 50-term STEM glossary (`ed02.suite.session_glossary`) injected **mid-session** via `config.update` (provider acks: 1); it is not built per utterance.
- Seeds: noise/mixing seed 20261218; LLM `seed=20261218`, temperature 0.2.
- Results files: pipeline `suite-20261218-184516.json`, recall `suite-20261218-184516.json` (in `backend/ed02/results/`).

## 3. Results vs mandatory baselines
| Metric | Our result | Target | Met? |
|---|---:|---:|:-:|
| TTFA p50 (vad.speech_end → first tutor sample out) | 486 ms | < 900 ms | yes |
| TTFA p95 | 854 ms | < 1500 ms | yes |
| Barge-in cutoff p50 / max (vad.speech_start → output silent) | 22 ms / 46 ms | < 300 ms | yes |
| Stale tutor audio after a cut | 0 samples | 0 | yes |
| Barge-ins detected | 10/10 | all | — |
| Term recall, STT with keyterm prompting (25 terms) | 88.0% | > without | **no** |
| Term recall, STT without keyterms (baseline) | 92.0% | baseline | — |
| Term recall, full pipeline raw / after term fix | 100.0% / 100.0% | — | — |
| False speech starts: noise-only window / during session | 0 in 10.0 s / 0 | low | — |
| False barge-in pauses (tutor echo + babble) | 0 | 0 | — |

TTFA is measured from the server's `vad.speech_end` event to the first tutor sample actually output by the real-time player (headless suite). The browser HUD measures the same span to the first **audible** sample (AudioContext output timestamp, includes device output latency). Median true end-of-speech → `vad.speech_end` hang-over: 381 ms. Early-generation share: 0.75.

## 4. Ablation / failure analysis
- Biggest latency gain: **early generation during the hang-over**. STT is closed at a 200 ms soft endpoint, so the final transcript usually arrives before `vad.speech_end`. The LLM and TTS start on it, but audio is held until `vad.speech_end`. If the learner resumes, the early answer is dropped unheard. Other gains: pre-warmed TTS sockets (recycled at 18 s because the provider drops idle ones at ~30–40 s), a hedged LLM request after 450 ms, and a short first TTS clause.
- Barge-in: on `vad.speech_start` the player pauses on the next render quantum. After 220 ms of speech (or a non-filler partial) the turn fence advances: buffered and late frames of the old turn are dropped, and the LLM/TTS are cancelled. A cough is rejected and playback resumes.
- Noise: Silero labels classroom babble as speech in ~97% of windows, so turns start only when the level is 8 dB above the rolling background median (3 dB to continue). A Geigel-style double-talk gate uses the client's playback reference to stop tutor echo from self-interrupting.
- Note: Headline numbers are the Sarvam run of 18 Dec 18:45 IST (the keyterm ablation was rerun at 18:46 with 100%/100%; the 18:45 pass scored 92%/88% because the provider returned two empty transcripts). Sarvam credits ran out at about 19:50 the same evening and every later run used the free fallback chain automatically. Free-stack measurements on the same 20 utterances (Groq Qwen LLM, Edge TTS): with Gemini 3.1-flash-lite as STT the 25-term recall ablation gave 68% without and 92% with keyterms (results file suite-20261218-20*.json, free-gemini run); pipeline TTFA on the free stack was 1.0 to 4 s and only 6 to 17 of 20 turns produced server audio because Edge TTS stalled and the engine handed those turns to browser speech, which the headless suite cannot hear. Local Faster-Whisper small on the RTX 3050 recalled under 30% of terms at 10 dB and is kept only as the offline last resort. The network that evening was degraded (0.1 MB/s downloads, multi-second API stalls), which inflates every free-stack latency above.
- Known failure modes: the learner speaking more softly than the babble (SNR < ~8 dB); very loud speakers without browser AEC (use a headset); STT hallucinating short words from babble (filler-only turns are ignored); speech the STT does not support in the session's language code.

## 5. Hardware & runtime
- AMD64 Family 23 Model 96 Stepping 1, AuthenticAMD, 15.4 GB RAM, Windows 11, GPU NVIDIA GeForce RTX 3050 Laptop GPU, 4096 MiB (used only by the local Faster-Whisper fallback). Local: Silero VAD (ONNX, ~0.3 ms per 32 ms window). Providers in this run: stt `sarvam saaras:v4`, llm `sarvam sarvam-105b`, tts `sarvam bulbul:v4-flash`. Fallbacks (automatic, free): Faster-Whisper `small` STT, Groq/Gemini/local LLM chain, Edge neural TTS, browser speech.
- Server-side first audio vs `vad.speech_end` p50: 474 ms. Session start (sockets warm): about 1 s.

## 6. Reproduce
```
.\run_ed02.ps1 -Install                                 # once: venv + requirements (Python 3.12)
cd backend; .\run_ed02_server.ps1                        # engine on http://127.0.0.1:8765 (keys in backend\.env)
.venv\Scripts\python.exe -m ed02.suite --idle-noise 10  # full suite + 25-term ablation, seed 20261218 (about 8 min)
.venv\Scripts\python.exe -m ed02.report                # rewrite this file from the newest results
.venv\Scripts\python.exe -m pytest ed02/tests -q        # 39 offline tests (VAD, fence, providers, TTS chain)
```
Fallback paths were exercised the same day with `ED02_STT=whisper`, `ED02_TTS=edge` and by cutting the provider mid-turn (see `ed02/tests/test_tts_turn.py`); the Android report that preceded this engine is kept at `docs/EVAL_REPORT_ANDROID.md`.
