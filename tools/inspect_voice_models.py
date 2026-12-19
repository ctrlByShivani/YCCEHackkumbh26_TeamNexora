import json
from pathlib import Path
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
models=['Wespeaker/wespeaker-ecapa-tdnn512-LM','TigreGotico/audiosronnx-voiceisolator','Scicom-intl/voice-isolator-cpu','VoVanPhuc/HarmoChrono','bitsydarel/usef-tse-onnx']
results={}
for name in models:
    try:
        with urllib.request.urlopen('https://huggingface.co/api/models/'+name,timeout=25) as r: data=json.load(r)
        results[name]={'sha':data.get('sha'),'license':data.get('cardData',{}).get('license'),'files':[f['rfilename'] for f in data.get('siblings',[])]}
    except Exception as e:results[name]={'error':type(e).__name__}
dest=ROOT/'tools/cache/voice-model-catalog.json'
dest.parent.mkdir(parents=True,exist_ok=True)
dest.write_text(json.dumps(results,indent=2),encoding='utf8')
print(json.dumps(results,indent=2))
