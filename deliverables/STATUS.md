# Current delivery status — VoiceLock AI + STEM Intelligence (`v1.1.0`)

Package **`com.anuvad.in`** (`versionName = 1.1.0`, `versionCode = 2`), Firebase project `anuvad-aii`. Deliverable APK: **`deliverables/AnuvadAI-VoiceLock.apk`**.

Implemented and verified in this update:
- **VoiceLock AI** (`Scicom agent-10m int8` + `WeSpeaker ECAPA-TDNN512-LM` active-speech verification + adaptive SNR + `AndroidKeyStore` AES-GCM storage + consent & guardian gates + Balanced/Strict/Open modes + recalibration recommendation).
- **Two-stage intelligent barge-in** (`playback: duck` on 40 ms target onset -> Stage-2 ECAPA confirmation or `playback: resume` without cancelling ongoing tutor playback).
- **STEM Intelligence** (up to 50 topic-aware keyterms within Sarvam's 8 KB URL limit, conservative technical-term correction preserving `raw_text`, Question Acceptance Controller, `< 2 ms` in-memory RAG, and AST-allowlisted SymPy math/calculus/matrix/SI-unit verification + Python `ast.parse` code checks).
- **Extended Engineering Telemetry** & Android UI preserving the white/black/orange design, verified on physical `Motorola Edge 60 Pro` (`ZA22355GSL`).
- **Tests & Benchmarks**: 43 backend pytest cases PASS, Android `:app:assembleDebug :app:testDebugUnitTest :app:lintDebug` PASS, live WebRTC VoiceLock room check PASS, 15-scenario synthetic speaker-mix (100% primary acceptance / 0% background false acceptance), ED-02 10 dB synthetic suite (100% term recall / 2.05% WER), and 16-question STEM key (100% accuracy).

Still unmeasured: physical acoustic loopback TTFA (`<900/1500 ms`), physical speaker barge-in cutoff (`<300 ms`), zero audible stale audio, consented human classroom recordings (`evaluation/corpus.json`), low-end 2–3 GB RAM handset soak, and TalkBack accessibility pass. Restart the local supervisor (`tools/start-local-backend.ps1`) if an older `v1.0.0` background `uvicorn` process is still bound to `127.0.0.1:8000`.
