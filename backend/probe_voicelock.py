"""Model contract/CPU benchmark with licensed LibriTTS-R and synthetic TTS.
No handset recording. Never writes audio or embeddings to the report.
"""
import asyncio, json, time
from pathlib import Path
import numpy as np
from voice_isolator_runtime import OnnxStream
from check_live_services import synthesize
from server import app  # loads private environment, never prints it

ROOT=Path(__file__).resolve().parents[1]
MODEL=ROOT/'backend/models/voice-isolator/agent-10m/int8'
def cosine(a,b):
    return float(np.dot(a.ravel(),b.ravel())/(np.linalg.norm(a)*np.linalg.norm(b)+1e-12))

async def main():
    started=time.perf_counter();s=OnnxStream(MODEL,live_enroll=False,max_frames=2)
    load_ms=(time.perf_counter()-started)*1000
    a=np.load(MODEL.parents[1]/'voice_isolator/resources/voicebot_decoy.npy').astype(np.float32)/32768
    b=np.frombuffer(await synthesize('en-IN','Explain how acceleration changes the velocity of an object. What is the derivative of x squared?'),dtype='<i2').astype(np.float32)/32768
    start=time.perf_counter();emb=s.embed(a);embed_ms=(time.perf_counter()-start)*1000
    s.emb=emb
    stats=[]
    for name,x in [('enrolled',a),('different_synthetic',b),('overlap',np.tile(a,3)[:len(b)]*.5+b*.5)]:
        s.reset();s.emb=emb
        timings=[];parts=[]
        for n in range(0,len(x)-319,320):
            t=time.perf_counter();parts.append(s.push(x[n:n+320]));timings.append((time.perf_counter()-t)*1000)
        y=np.concatenate(parts)
        stats.append(dict(case=name,input_seconds=len(y)/16000,extraction_p50_ms=float(np.median(timings)),extraction_p95_ms=float(np.percentile(timings,95)),realtime_factor=sum(timings)/(len(y)/16),input_similarity=cosine(emb,s.embed(x)),output_similarity=cosine(emb,s.embed(y)),attenuation_db=float(10*np.log10((np.mean(y*y)+1e-12)/(np.mean(x*x)+1e-12)))))
    result=dict(kind='limited CPU model probe; synthetic other speaker; not classroom evaluation',model_load_ms=load_ms,enrollment_4s_ms=embed_ms,embedding_dimensions=emb.size,inputs=[(i.name,i.shape) for i in s.enc.get_inputs()],results=stats)
    (ROOT/'deliverables/voicelock-model-probe.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
if __name__=='__main__':asyncio.run(main())
