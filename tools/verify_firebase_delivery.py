"""Check configured build and exclude server secrets from APK/source delivery."""
from pathlib import Path
import json
import re
import subprocess
import zipfile
from dotenv import dotenv_values

ROOT=Path(__file__).resolve().parents[1]
if __name__=='__main__':
    config=json.loads((ROOT/'android/app/google-services.json').read_text())
    clients=[c for c in config['client'] if c['client_info']['android_client_info']['package_name']=='com.anuvad.in']
    assert clients and config['project_info']['project_id']=='anuvad-aii'
    generated=ROOT/'android/app/build/generated/source/buildConfig/debug/ai/anuvad/app/BuildConfig.java'
    fields=dict(re.findall(r'public static final String\s+(\w+)\s*=\s*"(.*?)";',generated.read_text()))
    assert fields['APPLICATION_ID']=='com.anuvad.in'
    required=['FIREBASE_APP_ID','FIREBASE_API_KEY','FIREBASE_PROJECT_ID','GOOGLE_WEB_CLIENT_ID']
    assert all(fields.get(k) for k in required)
    env=dotenv_values(ROOT/'backend/.env')
    admin=json.loads((ROOT/'backend/.secrets/firebase-admin.json').read_text())
    secrets=[env[k].encode() for k in ['SARVAM_API_KEY','LIVEKIT_API_KEY','LIVEKIT_API_SECRET'] if env.get(k)]
    secrets.extend(value.encode() for key,value in env.items() if value and len(value)>10 and key.endswith(('API_KEY','API_SECRET','TOKEN','PASSWORD')))
    secrets.append(admin['private_key'].splitlines()[2].encode())
    checked=[]
    for path in [ROOT/'android/app/build/outputs/apk/debug/app-debug.apk',ROOT/'deliverables/AnuvadAI-source.zip']:
        if not path.exists():continue
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if name.endswith('/'):continue
                raw=archive.read(name)
                assert not any(value in raw for value in secrets),f'Server secret detected in {path.name}: {name}; delivery blocked.'
                assert not name.startswith('backend/.secrets/')
                assert not name.startswith('backend/.runtime/')
        checked.append(path.name)
    cache=ROOT/'tools/cache/ignore-check.git'
    if not cache.exists():subprocess.run(['git','init','--bare',str(cache)],check=True,capture_output=True)
    paths=['anuvad-aii-firebase-adminsdk-fbsvc-0d2ef54eb4.json','google-services (3).json','android/app/google-services.json','backend/.secrets/firebase-admin.json','backend/.env','android/local.properties']
    command=['git',f'--git-dir={cache}',f'--work-tree={ROOT}','check-ignore','--no-index','-z','--stdin']
    checked_ignore=subprocess.run(command,input=('\0'.join(paths)+'\0').encode(),capture_output=True,check=True)
    ignored=set(checked_ignore.stdout.decode().split('\0'))
    assert all(p in ignored for p in paths),'A configuration file is not ignored by Git.'
    assert not dotenv_values(ROOT/'backend/.env.example').get('SARVAM_API_KEY')
    result={'package':fields['APPLICATION_ID'],'firebase_project':fields['FIREBASE_PROJECT_ID'],'firebase_build_fields_present':all(fields.get(k) for k in required),'backend_admin_project_matches':admin['project_id']==fields['FIREBASE_PROJECT_ID'],'server_secret_scan_passed':checked,'git_ignore_verified':paths,'livekit_missing':[k for k in ['LIVEKIT_URL','LIVEKIT_API_KEY','LIVEKIT_API_SECRET'] if not env.get(k)],'github_upload_performed':False}
    (ROOT/'deliverables/firebase-delivery-verification.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result,indent=2))
