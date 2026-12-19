"""Pinned Apache-2.0 upstream model/runtime download; no enrollment recordings."""
from pathlib import Path
import hashlib
import json
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
expected_path=ROOT/'backend/models-manifest.json'
expected=json.loads(expected_path.read_text(encoding='utf8')) if expected_path.exists() else {}
REV='e5799ee4a33539658cc349a6d1b063694e382e87'
BASE='https://huggingface.co/Scicom-intl/voice-isolator-cpu/resolve/'+REV+'/'
FILES=['README.md','LICENSE','agent-10m/int8/config.json','agent-10m/int8/enroll.onnx','agent-10m/int8/step.onnx','voice_isolator/__init__.py','voice_isolator/backends.py','voice_isolator/isolator.py','voice_isolator/onnx_stream.py','voice_isolator/README.md','voice_isolator/resources/LICENSE.voicebot_decoy','voice_isolator/resources/voicebot_decoy.npy']
dest=ROOT/'backend/models/voice-isolator'
manifest={'repository':'Scicom-intl/voice-isolator-cpu','revision':REV,'files':{}}
for name in FILES:
    path=dest/name;path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        with urllib.request.urlopen(BASE+name,timeout=90) as r:path.write_bytes(r.read())
    manifest['files'][name]={'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    pinned=expected.get('files',{}).get(name,{}).get('sha256')
    if pinned and manifest['files'][name]['sha256']!=pinned:raise RuntimeError('Model integrity check failed: '+name)
    print(name,path.stat().st_size,flush=True)
(dest/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf8')

ecapa=ROOT/'backend/models/ecapa'
ecapa.mkdir(parents=True,exist_ok=True)
e_rev='a2f3dcb1c8702caccc7a55ceb57f5e8d1842112b'
for name in ['README.md','config.yaml','voxceleb_ECAPA512_LM.onnx']:
    path=ecapa/name
    if not path.exists():
        with urllib.request.urlopen('https://huggingface.co/Wespeaker/wespeaker-ecapa-tdnn512-LM/resolve/'+e_rev+'/'+name,timeout=120) as r:path.write_bytes(r.read())
    print('ecapa/'+name,path.stat().st_size,flush=True)
    manifest.setdefault('ecapa',{})[name]={'revision':e_rev,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    pinned=expected.get('ecapa',{}).get(name,{}).get('sha256')
    if pinned and manifest['ecapa'][name]['sha256']!=pinned:raise RuntimeError('Model integrity check failed: ecapa/'+name)
(dest/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf8')
