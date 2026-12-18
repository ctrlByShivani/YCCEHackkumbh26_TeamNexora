"""Package APK and source archive; exclude credentials, caches, virtualenv and build outputs."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import zipfile
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'deliverables'

if __name__ == '__main__':
    apk = ROOT / 'android/app/build/outputs/apk/debug/app-debug.apk'
    assert apk.is_file() and apk.read_bytes()[:2] == b'PK'
    shutil.copy2(apk, OUT / 'AnuvadAI-VoiceLock.apk')
    shutil.copy2(apk, OUT / 'AnuvadAI-debug.apk')
    frozen = subprocess.check_output([str(ROOT / 'backend/.venv/Scripts/python.exe'), '-m', 'pip', 'freeze'], text=True)
    (ROOT / 'backend/requirements-lock.txt').write_text(frozen, encoding='utf8')
    for path in OUT.rglob('*'):
        if path.is_file() and path.suffix in {'.txt', '.log', '.md', '.xml', '.json'}:
            data = path.read_bytes()
            if data.startswith(b'\xff\xfe'):
                try:
                    path.write_text(data.decode('utf-16'), encoding='utf8')
                except PermissionError:
                    continue
    report_dir = OUT / 'test-reports'
    report_dir.mkdir(exist_ok=True)
    for path in (ROOT / 'android/app/build/test-results/testDebugUnitTest').glob('TEST-*.xml'):
        shutil.copy2(path, report_dir / path.name)
    for path in (ROOT / 'android/app/build/outputs/androidTest-results/connected/debug').glob('TEST-*.xml'):
        shutil.copy2(path, report_dir / path.name)
    for suffix in ('txt', 'html', 'xml'):
        path = ROOT / f'android/app/build/reports/lint-results-debug.{suffix}'
        if path.exists():
            shutil.copy2(path, report_dir / path.name)
    archive = OUT / 'AnuvadAI-source.zip'
    excluded = {'build', '.gradle', '.kotlin', '.venv', '.secrets', '.runtime', '__pycache__', '.pytest_cache', 'cache', 'models'}
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
        for top in ['android', 'backend', 'docs', 'evaluation', 'tools']:
            for path in (ROOT / top).rglob('*'):
                rel = path.relative_to(ROOT)
                if not path.is_file() or any(p in excluded for p in rel.parts):
                    continue
                if rel.parts[:2] == ('evaluation', 'audio'):
                    continue
                if rel.parts[:3] in {('backend','ed02','runs'),('backend','ed02','data')} or path.suffix=='.log':
                    continue
                if path.name in {'local.properties', '.env'} or path.name.startswith('google-services') or path.suffix in {'.jks', '.keystore', '.pyc'}:
                    continue
                if 'service-account' in path.name or 'firebase-adminsdk' in path.name:
                    continue
                bundle.write(path, str(rel))
        for name in [
            'README.md', '.gitignore', 'EVAL_REPORT.md', 'Anuvad_AI_Android_Prompt.md',
            'VOICELOCK_IMPLEMENTATION.md', 'AUDIO_PIPELINE.md', 'BENCHMARK_RESULTS.md', 'MODEL_LICENSES.md',
        ]:
            if (ROOT / name).exists():
                bundle.write(ROOT / name, name)
        for name in [
            'STATUS.md', 'EVAL_REPORT.md', 'final-build.log', 'backend-tests.log', 'final-device-check.log',
            'firebase-build-final.log', 'backend-tests-firebase.log', 'firebase-signing-setup.json',
            'live-validation-build.log', 'backend-tests-live.log', 'live-services-check.json',
            'room-pipeline-check.json', 'accuracy-noise-check.json', 'local-autostart-check.json',
            'voicelock-benchmark.json', 'voicelock-model-probe.json', 'voicelock-live-room-check.json','voicelock-backend-tests.xml',
            'FINAL_VALIDATION.json','verified-math-speech-check.json',
            'barge-fix-build.log','barge-fix-backend-tests.log','barge-fix-ui-tests.log','barge-fix-live-room.log','concept-speech-check.json',
        ]:
            if (OUT / name).exists():
                bundle.write(OUT / name, 'deliverables/' + name)
    checksums = []
    for path in [OUT / 'AnuvadAI-VoiceLock.apk', OUT / 'AnuvadAI-debug.apk', archive]:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        checksums.append(f'{digest}  {path.name}')
    (OUT / 'SHA256.txt').write_text('\n'.join(checksums) + '\n', encoding='utf8')
    env = dotenv_values(ROOT / 'backend/.env')
    metadata = {
        'package': 'com.anuvad.in',
        'kotlin_namespace': 'ai.anuvad.app',
        'version_name': re.search(r'versionName\s*=\s*"([^"]+)"',(ROOT/'android/app/build.gradle.kts').read_text()).group(1),
        'version_code': int(re.search(r'versionCode\s*=\s*(\d+)',(ROOT/'android/app/build.gradle.kts').read_text()).group(1)),
        'min_sdk': 26,
        'target_sdk': 36,
        'signing': 'Android debug certificate; APK v2 verified',
        'apk_file': 'deliverables/AnuvadAI-VoiceLock.apk',
        'apk_bytes': (OUT / 'AnuvadAI-VoiceLock.apk').stat().st_size,
        'source_bytes': archive.stat().st_size,
        'checksums': checksums,
        'tested_device': 'Motorola Edge 60 Pro (ZA22355GSL)',
        'firebase_client_configured': (ROOT / 'android/app/google-services.json').is_file(),
        'firebase_admin_configured': bool(env.get('GOOGLE_APPLICATION_CREDENTIALS')),
        'sarvam_key_present': bool(env.get('SARVAM_API_KEY')),
        'livekit_configured': all(env.get(k) for k in ('LIVEKIT_URL', 'LIVEKIT_API_KEY', 'LIVEKIT_API_SECRET')),
        'voicelock_models': ['Scicom-intl/voice-isolator-cpu/agent-10m/int8 (Apache-2.0)', 'Wespeaker/wespeaker-ecapa-tdnn512-LM (CC BY 4.0)'],
    }
    if (OUT / 'voicelock-benchmark.json').exists():
        bench = json.loads((OUT / 'voicelock-benchmark.json').read_text(encoding='utf8'))
        metadata['voicelock_15_scenarios'] = bench['scenarios_15']['summary']
        metadata['ed02_suite_summary'] = {k: v for k, v in bench['ed02_suite'].items() if k != 'rows'}
        metadata['stem_accuracy_summary'] = {k: v for k, v in bench['stem_ground_truth'].items() if k != 'rows'}
    (OUT / 'BUILD_INFO.json').write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf8')
    print(json.dumps(metadata, indent=2))
