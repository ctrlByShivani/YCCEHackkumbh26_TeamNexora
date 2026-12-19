"""Summarize observed live checks without turning proxies/synthetic tests into benchmarks."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'deliverables'
def read(path):
    data=path.read_bytes()
    return data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf-8-sig',errors='replace')
def load(name):return json.loads(read(OUT/name))

def write_reports():
    assert 'BUILD SUCCESSFUL' in read(OUT/'live-validation-build.log')
    backend=int(re.search(r'(\d+) passed',read(OUT/'backend-tests-live.log')).group(1))
    unit=sum(int(ET.parse(p).getroot().get('tests','0')) for p in (ROOT/'android/app/build/test-results/testDebugUnitTest').glob('TEST-*.xml'))
    services=load('live-services-check.json')
    pipeline=load('room-pipeline-check.json')['results']
    accuracy=load('accuracy-noise-check.json')
    startup=load('local-autostart-check.json')
    assert all(c['status']=='PASS' for c in services['checks'].values())
    assert len(pipeline)==4 and all(c['status']=='PASS' for c in pipeline)
    assert all(c['status']=='PASS' for c in accuracy['accuracy'])
    assert startup['automatic_restart_verified'] and startup['usb_reverse_repair_verified']
    digest=hashlib.sha256((ROOT/'android/app/build/outputs/apk/debug/app-debug.apk').read_bytes()).hexdigest()
    report=f'''# Anuvad AI — actual integration results

App: `com.anuvad.in`, version 1.0.0, min/target SDK 26/36. Universal debug APK SHA-256 `{digest}`. Firebase project `anuvad-aii`; requested models `saaras:v4`, `sarvam-105b`, `bulbul:v4-flash`. Backend runs privately at 127.0.0.1:8000 under a Windows login supervisor; media/model providers still require Internet. No Git commit exists for the workspace.

| Check | Observed result |
|---|---|
| Firebase Admin + Google provider | Actual authenticated API requests PASS |
| Google user authentication | Actual phone classroom accepted the user's Firebase Google ID token |
| LiveKit control API | Actual signed room API request PASS |
| Sarvam LLM, Hindi/Marathi TTS/STT | Actual streamed requests PASS |
| Full WebRTC engine, Hindi | Recognized synthetic speech, returned non-silent tutor audio and native visual data: PASS |
| Full WebRTC engine, Marathi barge-in | Early speech cancelled the old generation and a fresh turn completed: PASS |
| Full WebRTC engine, English | English response and mid-session Physics → Computer Science detection: PASS |
| Synthetic noisy speech | Same real pipeline at measured 10 dB SNR: PASS |
| Basic known-answer checks | {len(accuracy['accuracy'])} real-model questions across Physics, Maths, Chemistry and CS: PASS |
| Synthetic noise-only VAD | 12 s fan/broadband/transient fixture: old {accuracy['noise_only']['legacy_silero_starts']} starts, classroom {accuracy['noise_only']['classroom_silero_starts']} starts; not real classroom noise |
| Local process/USB recovery | Own backend child restart and own USB bridge repair: PASS; login shortcut installed |
| Regression | {unit} Android unit tests, {backend} backend tests, assembleDebug and lint PASS |

The real handset joined a listening/speaking classroom with actual captions; Android app-ops showed microphone capture ended after the foreground session. The final noise/subject build was installed as an update. The older five emulator UI tests and startup/memory observations are historical; see INITIAL_EVAL_REPORT.md. Windows logout/reboot was not performed to test the login shortcut.

The four known-answer questions and synthesized speech/noise are explicitly smoke fixtures, not licensed student recordings or a general accuracy score. No raw audio from these tests is saved. The code-mixed official twenty-recording/25-term suite, actual classroom/crowd/echo false triggers and low-RAM/battery/CPU/TalkBack coverage are still NOT RUN.

**Acoustic targets remain unmeasured:** audible TTFA p50 <900 ms / p95 <1500 ms over twenty utterances; cutoff <300 ms and zero stale audible audio. Stage timings in room-pipeline-check.json are Python monotonic server first-frame proxies; they are not actual speaker output and are not compared as an acoustic pass. No unsynchronized server/Android clocks are subtracted. A captured loopback/acoustic test with provenance is still required.

Evidence: live-services-check.json, room-pipeline-check.json, accuracy-noise-check.json, local-autostart-check.json, phone-live-session.json, backend-tests-live.log and live-validation-build.log. The original official evaluation commands and consent requirements remain in evaluation/README.md.
'''
    (ROOT/'EVAL_REPORT.md').write_text(report,encoding='utf8')
    (OUT/'EVAL_REPORT.md').write_text(report,encoding='utf8')
    status=f'''# Current delivery status — local live voice enabled

Package **com.anuvad.in**, Firebase project anuvad-aii. The current debug APK is installed on the Motorola Edge 60 Pro. Google sign-in and an authenticated live classroom were observed. Firebase, LiveKit and Sarvam credentials are configured only in ignored private files; the source archive and APK are scanned for server secrets. No GitHub upload was performed.

Implemented and checked in this update:

- Automatic private local backend at http://127.0.0.1:8000, login shortcut, own-child crash restart and USB bridge repair. Duplicate launch reuses the existing supervisor.
- Android software WebRTC noise suppression, AEC, gain/high-pass/typing-noise processing; sustained-speech local interruption and a tuned Silero/Saaras classroom profile. The screen stays awake only in an active classroom. Capture remains full duplex and foreground-only.
- Automatic subject/topic detection from actual speech, mid-session glossary updates and model refinement off the TTS critical path. Native subject context, smartboard and actual summary topic update from typed events.
- Correct selected-language instructions, concise immediate answers and unit/assumption checks. Fixed the invalid TTS buffer setting that blocked real voice before provider setup.
- Actual WebRTC/provider tests passed in Hindi, Marathi and English; natural speech interruption, mid-session Physics/CS switching, decoded tutor audio, visual events and a 10 dB synthetic noisy input passed.
- Four basic real-model STEM answer checks passed. Synthetic noise-only VAD had zero false starts under both old/new profiles; this does not establish an improved classroom false-trigger rate.
- Build/lint, {unit} Android unit tests and {backend} backend tests pass. Detailed real results are in EVAL_REPORT.md and JSON evidence.

Use the app's Auto-detect subject option and ask a STEM question. The debug control URL is set automatically; keep this laptop running and the authorized phone connected over USB. Internet is still needed for LiveKit/Sarvam. For untethered use, deploy an actual HTTPS backend. See docs/LOCAL_SERVER.md for start/disable/recovery instructions.

Still unmeasured: actual audible TTFA/cutoff and stale audio after playback, recorded classroom/crowd/echo behavior, the official twenty-recording/25-term benchmark, broad multilingual STEM accuracy, representative low-RAM/CPU/battery/Perfetto/TalkBack and production signing. No synthetic test or server first-frame value is presented as that acceptance result.
'''
    (OUT/'STATUS.md').write_text(status,encoding='utf8')
    print(f'Live report: {unit} Android / {backend} backend tests; four real WebRTC scenarios PASS; acoustic benchmark unmeasured.')

if __name__=='__main__':write_reports()
