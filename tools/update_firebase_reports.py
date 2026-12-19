"""Record the Firebase/package update without reusing old voice/performance claims."""
from pathlib import Path
import hashlib
import json
import re
import shutil
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'deliverables'
def read(path):
    data=path.read_bytes()
    return data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf8',errors='replace')
def write_reports():
    if (OUT/'room-pipeline-check.json').exists() and (OUT/'local-autostart-check.json').exists():
        from update_live_reports import write_reports as write_live
        write_live()
        return
    assert 'BUILD SUCCESSFUL' in read(OUT/'firebase-build-final.log')
    assert '25 passed' in read(OUT/'backend-tests-firebase.log')
    for source,target in [(ROOT/'EVAL_REPORT.md',ROOT/'docs/INITIAL_EVAL_REPORT.md'),(OUT/'STATUS.md',ROOT/'docs/INITIAL_STATUS.md')]:
        if not target.exists():shutil.copy2(source,target)
    digest=hashlib.sha256((ROOT/'android/app/build/outputs/apk/debug/app-debug.apk').read_bytes()).hexdigest()
    firebase=json.loads((OUT/'firebase-signing-setup.json').read_text())
    env=dotenv_values(ROOT/'backend/.env')
    missing=[key for key in ('LIVEKIT_URL','LIVEKIT_API_KEY','LIVEKIT_API_SECRET') if not env.get(key)]
    report=f'''# Anuvad AI — EVAL_REPORT

**Voice acceptance remains NOT RUN. No acoustic latency or accuracy target is claimed.**

Current Android package: `com.anuvad.in`; Kotlin namespace: `ai.anuvad.app`; app/backend version 1.0.0; min/target SDK 26/36. Universal debug APK SHA-256: `{digest}`. No Git commit exists for this workspace. Provider region is not configured. Requested models remain `saaras:v4`, `sarvam-105b` and `bulbul:v4-flash`.

Firebase project `anuvad-aii` is configured for the exact Android package. The existing Android registration has this machine's debug SHA-1/SHA-256, Android/Web OAuth client entries and an enabled Google provider (verified through authenticated Firebase APIs). Server Admin credentials and the existing Sarvam key are local backend configuration only. LiveKit configuration is missing: {', '.join(missing)}.

| Gate | Target | Actual |
|---|---|---|
| Audible TTFA | p50 <900 ms, p95 <1500 ms over 20 utterances | NOT RUN; 0 acoustic samples |
| Audible interruption | <300 ms, zero stale audio | NOT RUN; 0 acoustic samples |
| Raw English STEM recall | 25 terms, hints on/off, clean/noisy | NOT RUN; recordings not supplied |
| Classroom noise/echo | 10 dB SNR, labeled false triggers | NOT RUN; real noise/capture not supplied |
| Current configured build | Compile, unit tests, lint | PASS: 12 Android unit tests; lint 0 errors; Android instrumentation APK compiled |
| Backend tests | Auth, isolation, cancellation, evaluation primitives | PASS: 25 tests; synthetic fixtures are excluded from benchmarks |
| Actual phone installation | Install and open | PASS: Motorola Edge 60 Pro, `com.anuvad.in/ai.anuvad.app.MainActivity` |
| Google account sign-in | Real student completes login | NOT RUN; user account selection required |

The original five emulator UI tests, responsive screenshots and debug startup/memory observations are documented in `docs/INITIAL_EVAL_REPORT.md`. They predate the Firebase/package update and must not be represented as new configured-build acoustic or real-device performance results. Current build logs: `firebase-build-final.log`; backend logs: `backend-tests-firebase.log`.

The twenty original code-mixed scripts cover 25 English STEM terms but contain no recorded audio. The evaluator uses paired clean/noisy conditions, deterministic 10 dB RMS mixing with seed 20261218 plus index, raw recall and explicit failures, and noise-only Saaras/Silero VAD counts. The acoustic analyzer requires one capture clock and provenance per row, uses nearest-rank percentiles, includes failed turns and never subtracts unsynchronized Android/server timestamps. Baseline/delta, audible cutoff, stale audio, live hint cost and actual voice STEM accuracy remain unavailable until the configured engine and consented corpus run.

Remaining gates: LiveKit credentials, reachable control backend, actual sign-in, provider quota/voice suitability, real mic/speaker/Bluetooth/phone-call/background/reconnect behavior, acoustic corpus/loopback, low-RAM/CPU/battery/Perfetto/TalkBack and production signing. No paid fallback or fake audio was enabled.
'''
    (ROOT/'EVAL_REPORT.md').write_text(report,encoding='utf8')
    (OUT/'EVAL_REPORT.md').write_text(report,encoding='utf8')
    status='''# Current delivery status — Firebase configured

Package **com.anuvad.in**, matching the supplied Firebase registration; Kotlin namespace ai.anuvad.app. The rebuilt universal debug APK was installed and opened on the Motorola Edge 60 Pro. This is a separate Android application identity from the earlier ai.anuvad.app install.

Completed in this update:

- Configured canonical Android Firebase JSON, Google Web client, existing server account and project anuvad-aii.
- Registered this machine's public debug SHA-1/SHA-256; verified Android/Web OAuth clients and Google provider enabled.
- Moved the existing Sarvam key from the example template into ignored backend/.env. Backend/.env.example is credential-free.
- Preserved server-only Admin credentials in backend/.secrets/firebase-admin.json; no service account or provider key is placed in Android.
- Expanded Git exclusions and source archive exclusions for original JSON files, canonical config, private directory and environment. No GitHub upload was performed.
- Configured build, 12 Android unit tests and lint pass; instrumentation test APK compiles. Backend: 25 tests pass. Firebase API and build checks do not claim a completed student sign-in.

Missing for live voice: LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET and a reachable backend URL. See docs/FIREBASE_LIVEKIT_SETUP.md for exact dashboard and .env steps. Live Google account login, cloud voice and acoustic benchmarks remain untested. Original UI suite/history and other unverified hardware gates are retained in docs/INITIAL_STATUS.md and EVAL_REPORT.md.

The original native screens, streaming engine, cancellation fences, native smartboard, opt-in history, telemetry and real evaluation tooling remain in the source. APK signing/hash and credential-scan evidence are delivered alongside the APK. README.md contains build/run commands. Firebase client config and server credentials are intentionally excluded from the source ZIP; obtain the matching client JSON from Firebase when setting up another machine.
'''
    (OUT/'STATUS.md').write_text(status,encoding='utf8')
    print('Updated reports for com.anuvad.in; acoustic metrics remain NOT RUN.')

if __name__=='__main__':write_reports()
