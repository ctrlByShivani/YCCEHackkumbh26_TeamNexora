from pathlib import Path
import hashlib
import json
import math
import platform
import re
import shutil
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'deliverables'
def read(path):
    data=Path(path).read_bytes()
    return data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf8',errors='replace')
def tests(path):
    roots=[ET.parse(p).getroot() for p in path.glob('TEST-*.xml')]
    return sum(int(r.get('tests','0')) for r in roots),sum(int(r.get('failures','0'))+int(r.get('errors','0')) for r in roots)
if __name__=='__main__':
    if (OUT/'room-pipeline-check.json').exists() and (OUT/'local-autostart-check.json').exists():
        from update_live_reports import write_reports
        write_reports()
        raise SystemExit(0)
    if (ROOT/'android/app/google-services.json').exists() and (OUT/'firebase-build-final.log').exists():
        from update_firebase_reports import write_reports
        write_reports()
        raise SystemExit(0)
    assert 'BUILD SUCCESSFUL' in read(OUT/'final-build.log')
    unit,uf=tests(ROOT/'android/app/build/test-results/testDebugUnitTest')
    device,df=tests(ROOT/'android/app/build/outputs/androidTest-results/connected/debug')
    assert uf==df==0
    backend=re.search(r'(\d+) passed',read(OUT/'backend-tests.log')).group(1)
    starts=json.loads((OUT/'startup-measurements.json').read_text())
    times=sorted(x['total_ms'] for x in starts['starts'])
    p50=times[math.ceil(len(times)*.5)-1];p95=times[math.ceil(len(times)*.95)-1]
    memory=read(OUT/'memory.txt')
    pss=re.search(r'TOTAL PSS:\s*(\d+)',memory).group(1)
    lint=read(ROOT/'android/app/build/reports/lint-results-debug.txt')
    match=re.search(r'(\d+) errors, (\d+) warnings',lint)
    digest=hashlib.sha256((ROOT/'android/app/build/outputs/apk/debug/app-debug.apk').read_bytes()).hexdigest()
    report=f'''# Anuvad AI — EVAL_REPORT

**Voice acceptance: NOT RUN. No latency or accuracy targets are claimed.**

Build: Android/backend 1.0.0, `ai.anuvad.app`, min SDK 26 / target 36. Debug universal APK; SHA-256 `{digest}`. Workspace had no existing source/backend or Git commit. Host: {platform.system()} {platform.release()}, {platform.machine()}, Python {platform.python_version()}, installed JDK 21 / Gradle 8.13. Tested client: BalMitra_QA36, Android 16 / API 36, x86_64 emulator with software graphics and 2 GiB configured RAM. Provider region: unconfigured. Models explicitly configured: Saaras v4, Sarvam 105B, Bulbul v4 Flash.

| Gate | Target | Actual result |
|---|---|---|
| Audible TTFA | p50 <900 ms; p95 <1500 ms, 20 utterances | NOT RUN; 0 acoustic samples |
| Barge-in to actual silence | <300 ms; zero stale audio | NOT RUN; 0 acoustic samples |
| Raw English STEM term recall | 25 terms, paired hints on/off | NOT RUN; no licensed/consented recordings supplied |
| Classroom noise / false triggers | 10 dB SNR, echo/noise labels | NOT RUN; no real noise recording supplied |
| Build, unit, lint, emulator UI | Build/install; tests pass | PASS: {unit} Android unit, {device} device, {backend} backend tests; lint {match.group(1)} errors / {match.group(2)} warnings |
| Debug process-cold startup to auth | Diagnostic only | n={len(times)}, nearest-rank p50 {p50} ms, p95 {p95} ms |
| Idle debug memory | Diagnostic only | TOTAL PSS {pss} KiB; see memory.txt |

Startup measurements retain ART/system caches, use software-rendered emulator output and are **not voice TTFA or representative-phone performance**. `gfxinfo.txt` contains too few startup frames for a 60 fps conclusion. CPU, battery, real-device streaming jank and low-RAM handset profiling are NOT RUN. No raw audio was captured for the unconfigured classroom; the microphone app-ops snapshot is included.

Reproduction: `android\\gradlew.bat --offline :app:assembleDebug :app:testDebugUnitTest :app:lintDebug :app:connectedDebugAndroidTest`; `backend\\.venv\\Scripts\\python.exe -m pytest backend -q`. See final-build.log, backend-tests.log and test-reports. Manual UI smoke covers theme/language, setup/actual local health, unknown telemetry, 320 dp + 1.5x fonts, landscape and tablet idle layout. The header was adjusted after visual inspection of the narrow layout.

The twenty original code-mixed scripts cover exactly 25 English terms but contain **no recordings**. The configured evaluator performs paired clean/noisy trials, deterministic noise mixing (seed 20261218 + utterance index, measured RMS 10 dB SNR), raw phrase recall, failures/timeouts and labeled noise-only Saaras/Silero VAD counts. Baseline/delta: unavailable until actual execution. Acoustic timestamps use one monotonic capture clock; nearest-rank percentiles, failures and capture provenance are preserved by analyze_timings.py. Server first-frame proxies never become audible TTFA. Synthetic transport, ONNX-silence and noise-mixer tests are excluded from benchmark results.

Blockers: Firebase client configuration/web OAuth ID, real HTTPS backend URL, Firebase server account, Sarvam/LiveKit credentials, consented corpus/noise and real handset/acoustic capture. No production signing key was supplied. See evaluation/manual-device-checklist.md for all live gates still requiring validation.
'''
    (ROOT/'EVAL_REPORT.md').write_text(report,encoding='utf8')
    (OUT/'EVAL_REPORT.md').write_text(report,encoding='utf8')
    status=f'''# Delivery status

Install `AnuvadAI-debug.apk`: package `ai.anuvad.app`, version 1.0.0 (1), min Android 8 / API 26, target API 36. Universal debug certificate, APK v2 signature verified. The actual APK was installed and launched on Android 16 emulator BalMitra_QA36. See SHA256.txt and BUILD_INFO.json.

## Implemented

- Native Compose white/gray rounded-card interface, original orange waveform/launcher/book assets, black controls, floating navigation, dark/system theme and English/Hindi/Marathi resources.
- Splash/onboarding, honest Google setup/sign-in UI, home/topic/subject/language, classroom, transcript/native smartboard, summary/history, settings/privacy, engineering and evaluation lab.
- Credential Manager/Firebase client integration with restoration/cancel/error/sign-out; server Firebase Google-token verification, owner isolation, room tokens, rate/concurrency/duration limits.
- Continuous LiveKit WebRTC audio, SDK AEC/routing/focus ownership, Silero early speech cancellation, pooled Sarvam streaming STT/LLM/TTS, generation fences, separate visual task, dynamic recognition hints, reconnect synchronization and foreground release logic.
- DataStore preferences, opt-in app-private Room transcripts, real search/delete/clear, share exports, same-clock stage timings and unknown acoustic metrics.
- Authenticated evaluation jobs, 20 original scripts / 25 terms, deterministic 10 dB mixer, paired clean/noisy recognition, noise-only VAD counts and acoustic annotation analyzer. No benchmark results fabricated.

## Verified

Final Gradle build and lint pass ({match.group(1)} errors / {match.group(2)} warnings); {unit} Android unit tests, {device} emulator tests and {backend} backend tests pass. Warnings include pinned dependency/catalog/style recommendations; they are retained in the lint report rather than suppressed. Test fixtures are never shipped as student session data or included as benchmark measurements.

Manual UI tests inspect real native screen rendering, localization/theme changes, real local control health, diagnostics without fabricated values, and idle classroom controls at narrow/large-font, landscape and tablet configurations. Debug startup/memory observations are in EVAL_REPORT.md; representative performance is unmeasured.

## Blocked / unverified

The developer deferred credentials. Google cloud authentication, real Marathi/Hindi/English recognition, spoken tutor/STEM correctness, provider quota/voice suitability, audible TTFA, natural barge-in cutoff, zero stale RTP audio, classroom echo/noise false triggers and live hint-application latency are NOT VERIFIED. The streaming path is implemented and its SDK signatures/cleanup and cancellation behavior are tested; no successful provider call is claimed.

Physical mic/speaker/Bluetooth/earpiece behavior, real phone-call/audio-focus transitions, live network handoff/token expiry/reconnect, process death during real audio, TalkBack on a physical phone, low-RAM phone/tablet streaming, CPU/battery/Perfetto and release R8/runtime behavior remain untested. Production signing and persistent HTTPS deployment await actual configuration. The supplied server is a single-process persistent implementation; multi-worker operation needs shared ownership/state. Some technical/provider diagnostic messages remain English.

## Files

README.md gives exact Windows and Firebase/Sarvam/LiveKit setup. docs/ARCHITECTURE.md describes the contract and cancellation limits. docs/ASSETS.md documents artwork provenance. The source archive excludes SDK paths, credentials, virtualenvs and build caches. final-build.log and backend-tests.log are the authoritative successful checks; earlier logs retain the compilation/runtime issues fixed during development.
'''
    (OUT/'STATUS.md').write_text(status,encoding='utf8')
    print(f'Reports: {unit} unit / {device} device / {backend} backend; startup n={len(times)} p50={p50} p95={p95}.')
