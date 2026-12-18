# EVAL_REPORT.md — Anuvad AI native Android / ED-02

**Status: engineering build validated; native stage performance gates not yet demonstrated.**

Track: ED-02 Sub-second vernacular voice STEM engine. Team/repo/freeze SHA: owner to supply; no public GitHub upload performed. Runtime: native package `com.anuvad.in`, local FastAPI/LiveKit backend, Sarvam cloud speech. Source snapshot hashes: `deliverables/FINAL_VALIDATION.json`.

## Dataset and measurement boundaries

Development evidence uses 20 authored code-mixed Marathi/Hindi STEM scripts, 25 terms, licensed provider-synthetic voices, seeded synthetic fan/babble/echo at 10 dB SNR (`20261218`). It is not a held-out human auditorium dataset. The original consented-human manifest remains unpopulated. No stage/judge inputs were obtained or used for fitting.

| Metric / gate | Native result | Target | Demonstrated? |
|---|---|---|---|
| Audible TTFA p50 / p95, 20 utterances | Not measured on handset | <900 / <1500 ms | No |
| Genuine physical interruption cutoff | Not measured; identity confirmation and provisional mute reported separately | <300 ms | No |
| Stale physical audio after cancellation | Not measured; software turn fence tested | 0 | No |
| Synthetic dev technical recall, paired hints | Historical 25/25 both baseline and hints; no measured recall gain | accurate 25-term recall | Dev only |
| Human term recall / WER | Not run | held-out classroom accuracy | No |
| Speaker filtering | Historical synthetic 10/10 primary and 0/5 background accepted | >=95% primary; <5% false acceptance | Dev only |
| STEM answer accuracy | Historical 16-question dev check: 16/16 with grounding; not representative held-out accuracy | >=95% | Dev only |
| Current actual RTC smoke | PASS: background rejected, primary accepted, no background cancellation, genuine barge cancelled | real streaming behavior | Yes, synthetic input |

## Validation and failure analysis

Current checks: **85 backend tests, 17 Android unit tests, 6 emulator UI tests; debug build/lint pass; release R8 compilation PASS**. The installable APK uses the existing debug certificate for local USB operation. It is installed/launched on Motorola Edge 60 Pro. Automatic backend restart and USB reverse repair pass with phone and emulator attached. Tests and report data are in `deliverables/`.

VoiceLock is causal Scicom extraction plus independent ECAPA verification. Digital confirmation took roughly 0.5–1.2 s in the historical synthetic scenarios; early reversible mute is a separate stage. Uncertain voices can be rejected. Physical loudspeaker/earphone/Bluetooth, low-end device, battery/thermal and prolonged network-loss tests remain pending. This is not a guaranteed speaker separator, biometric authenticator, or production certification.

## Reproduction and cost

Run `.\tools\start-local-backend.ps1`; build with `android\gradlew.bat -p android :app:assembleDebug :app:testDebugUnitTest :app:lintDebug`. Unit suite: `backend\.venv\Scripts\python.exe -m pytest backend -q`. Real RTC smoke: `backend\.venv\Scripts\python.exe backend\check_voicelock_live_room.py`. Synthetic comparison: `backend\.venv\Scripts\python.exe backend\benchmark_voicelock.py`. See `BENCHMARK_RESULTS.md` and `docs/ED02_REQUIREMENTS.md` for scope. Separate web experimental results are in `docs/ED02_EXPERIMENT_REPORT.md` and are not native APK evidence.

Local models/verifiers need no model-service fee. Sarvam and LiveKit remain cloud services with credits/quotas; unlimited free operation is not established. No additional key or paid plan was required for this Android upgrade. See `docs/COST_AND_RELEASE_STATUS.md`.
