"""Summarize actual native validation without claiming physical acoustic results."""
from pathlib import Path
import hashlib,json,xml.etree.ElementTree as ET
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'deliverables'
def read(path):
    data=path.read_bytes()
    return data.decode('utf-16' if data.startswith(b'\xff\xfe') else 'utf-8-sig',errors='replace')
def cases(paths):
    rows=[c for p in paths for c in ET.parse(p).getroot().iter('testcase')]
    return {'tests':len(rows),'failures':sum(c.find('failure') is not None or c.find('error') is not None for c in rows)}
backend=cases([OUT/'voicelock-backend-tests.xml'])
android=cases((ROOT/'android/app/build/test-results/testDebugUnitTest').glob('TEST-*.xml'))
ui_log=OUT/('barge-fix-ui-tests.log' if (OUT/'barge-fix-ui-tests.log').exists() else 'voicelock-ui-tests.log')
build_log=OUT/('barge-fix-build.log' if (OUT/'barge-fix-build.log').exists() else 'voicelock-build.log')
ui='OK (6 tests)' in read(ui_log)
build='BUILD SUCCESSFUL' in read(build_log)
release_build=build and ':app:assembleRelease' in read(build_log) if build_log.name=='barge-fix-build.log' else (OUT/'voicelock-release-build.log').is_file() and 'BUILD SUCCESSFUL' in read(OUT/'voicelock-release-build.log')
live=json.loads((OUT/'voicelock-live-room-check.json').read_text(encoding='utf8'))
math_speech=json.loads((OUT/'verified-math-speech-check.json').read_text(encoding='utf8'))
restart=json.loads(read(OUT/'local-autostart-check.json'))
source_files=[p for top in ['backend','android/app/src','tools'] for p in (ROOT/top).rglob('*') if p.is_file() and p.suffix in {'.py','.kt','.xml','.ps1'} and not any(part in {'.venv','models','__pycache__','.runtime','.secrets','cache','data','runs','build'} for part in p.relative_to(ROOT).parts)]
hashes={str(p.relative_to(ROOT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(source_files)}
report={'generated_utc':datetime.now(timezone.utc).isoformat(),'backend':backend,'android_unit':android,'android_build_and_lint':build,'emulator_ui_tests':{'tests':6,'passed':ui},'real_rtc_synthetic_smoke':live['status'],'local_automatic_restart':restart['automatic_restart_verified'],'local_usb_repair':restart['usb_reverse_repair_verified'],'physical_audible_ttfa':'NOT MEASURED','physical_cutoff':'NOT MEASURED','human_heldout_accuracy':'NOT RUN','source_sha256':hashes,'scope':'Native APK validation. Supplemental browser experiments are not APK measurements.'}
assert build and ui and backend['failures']==0 and android['failures']==0
assert live['status']=='PASS' and restart['automatic_restart_verified'] and restart['usb_reverse_repair_verified']
assert math_speech['status']=='PASS' and math_speech['answer_llm_called'] is False
report['verified_math_rtc_speech']=math_speech
report['release_r8_compilation']=release_build
report['human_regression_report']='1.1.0 speed/accuracy/barge-in regression reported by user; 1.1.1 handset retest pending'
(OUT/'FINAL_VALIDATION.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
md=f'''# EVAL_REPORT.md — Anuvad AI native Android / ED-02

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
| Current actual RTC smoke | {live['status']}: background rejected, primary accepted, no background cancellation, genuine barge cancelled | real streaming behavior | Yes, synthetic input |

## Validation and failure analysis

Current checks: **{backend['tests']} backend tests, {android['tests']} Android unit tests, 6 emulator UI tests; debug build/lint pass; release R8 compilation {'PASS' if release_build else 'NOT RUN'}**. The installable APK uses the existing debug certificate for local USB operation. It is installed/launched on Motorola Edge 60 Pro. Automatic backend restart and USB reverse repair pass with phone and emulator attached. Tests and report data are in `deliverables/`.

VoiceLock is causal Scicom extraction plus independent ECAPA verification. Digital confirmation took roughly 0.5–1.2 s in the historical synthetic scenarios; early reversible mute is a separate stage. Uncertain voices can be rejected. Physical loudspeaker/earphone/Bluetooth, low-end device, battery/thermal and prolonged network-loss tests remain pending. This is not a guaranteed speaker separator, biometric authenticator, or production certification.

## Reproduction and cost

Run `.\\tools\\start-local-backend.ps1`; build with `android\\gradlew.bat -p android :app:assembleDebug :app:testDebugUnitTest :app:lintDebug`. Unit suite: `backend\\.venv\\Scripts\\python.exe -m pytest backend -q`. Real RTC smoke: `backend\\.venv\\Scripts\\python.exe backend\\check_voicelock_live_room.py`. Synthetic comparison: `backend\\.venv\\Scripts\\python.exe backend\\benchmark_voicelock.py`. See `BENCHMARK_RESULTS.md` and `docs/ED02_REQUIREMENTS.md` for scope. Separate web experimental results are in `docs/ED02_EXPERIMENT_REPORT.md` and are not native APK evidence.

Local models/verifiers need no model-service fee. Sarvam and LiveKit remain cloud services with credits/quotas; unlimited free operation is not established. No additional key or paid plan was required for this Android upgrade. See `docs/COST_AND_RELEASE_STATUS.md`.
'''
(ROOT/'EVAL_REPORT.md').write_text(md,encoding='utf8')
(OUT/'EVAL_REPORT.md').write_text(md,encoding='utf8')
print(json.dumps({k:v for k,v in report.items() if k!='source_sha256'},indent=2))
