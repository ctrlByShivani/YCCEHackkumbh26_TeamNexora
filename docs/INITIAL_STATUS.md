# Delivery status

Install `AnuvadAI-debug.apk`: package `ai.anuvad.app`, version 1.0.0 (1), min Android 8 / API 26, target API 36. Universal debug certificate, APK v2 signature verified. The actual APK was installed and launched on Android 16 emulator BalMitra_QA36. See SHA256.txt and BUILD_INFO.json.

## Implemented

- Native Compose white/gray rounded-card interface, original orange waveform/launcher/book assets, black controls, floating navigation, dark/system theme and English/Hindi/Marathi resources.
- Splash/onboarding, honest Google setup/sign-in UI, home/topic/subject/language, classroom, transcript/native smartboard, summary/history, settings/privacy, engineering and evaluation lab.
- Credential Manager/Firebase client integration with restoration/cancel/error/sign-out; server Firebase Google-token verification, owner isolation, room tokens, rate/concurrency/duration limits.
- Continuous LiveKit WebRTC audio, SDK AEC/routing/focus ownership, Silero early speech cancellation, pooled Sarvam streaming STT/LLM/TTS, generation fences, separate visual task, dynamic recognition hints, reconnect synchronization and foreground release logic.
- DataStore preferences, opt-in app-private Room transcripts, real search/delete/clear, share exports, same-clock stage timings and unknown acoustic metrics.
- Authenticated evaluation jobs, 20 original scripts / 25 terms, deterministic 10 dB mixer, paired clean/noisy recognition, noise-only VAD counts and acoustic annotation analyzer. No benchmark results fabricated.

## Verified

Final Gradle build and lint pass (0 errors / 47 warnings); 12 Android unit tests, 5 emulator tests and 25 backend tests pass. Warnings include pinned dependency/catalog/style recommendations; they are retained in the lint report rather than suppressed. Test fixtures are never shipped as student session data or included as benchmark measurements.

Manual UI tests inspect real native screen rendering, localization/theme changes, real local control health, diagnostics without fabricated values, and idle classroom controls at narrow/large-font, landscape and tablet configurations. Debug startup/memory observations are in EVAL_REPORT.md; representative performance is unmeasured.

## Blocked / unverified

The developer deferred credentials. Google cloud authentication, real Marathi/Hindi/English recognition, spoken tutor/STEM correctness, provider quota/voice suitability, audible TTFA, natural barge-in cutoff, zero stale RTP audio, classroom echo/noise false triggers and live hint-application latency are NOT VERIFIED. The streaming path is implemented and its SDK signatures/cleanup and cancellation behavior are tested; no successful provider call is claimed.

Physical mic/speaker/Bluetooth/earpiece behavior, real phone-call/audio-focus transitions, live network handoff/token expiry/reconnect, process death during real audio, TalkBack on a physical phone, low-RAM phone/tablet streaming, CPU/battery/Perfetto and release R8/runtime behavior remain untested. Production signing and persistent HTTPS deployment await actual configuration. The supplied server is a single-process persistent implementation; multi-worker operation needs shared ownership/state. Some technical/provider diagnostic messages remain English.

## Files

README.md gives exact Windows and Firebase/Sarvam/LiveKit setup. docs/ARCHITECTURE.md describes the contract and cancellation limits. docs/ASSETS.md documents artwork provenance. The source archive excludes SDK paths, credentials, virtualenvs and build caches. final-build.log and backend-tests.log are the authoritative successful checks; earlier logs retain the compilation/runtime issues fixed during development.
