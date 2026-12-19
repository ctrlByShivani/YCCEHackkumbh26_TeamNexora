"""Independent authored development keys; never judge/held-out accuracy claims.
Compare configured Sarvam models on the actual native prompt and grounding.
"""
import asyncio,json,time
from pathlib import Path
import numpy as np
from livekit.agents import APIConnectOptions
from livekit.plugins import sarvam
from benchmark_voicelock import STEM_GROUND_TRUTH
from engine import VoiceEngine
from rag import retrieve_stem_passages,format_rag_context
from verifier import verify_question_math,verified_spoken_result
from check_live_services import error_info

async def main():
    result={'scope':'16 authored dev keys; text inputs, not STT, physical TTFA or held-out accuracy','models':[]}
    for name in ('sarvam-105b','gemma4'):
        model=sarvam.LLM(model=name,reasoning_effort='none',max_tokens=200,temperature=.2)
        rows=[]
        try:
            for subject,language,question,verify in STEM_GROUND_TRUTH:
                engine=VoiceEngine('model-check',language,subject,'');await engine.source.aclose()
                start=time.monotonic();first=None;text=''
                try:
                    calculation=verify_question_math(question)
                    if calculation and calculation.get('verified'):
                        text=verified_spoken_result(calculation,language);kind='deterministic calculator'
                    else:
                        kind='LLM with retrieved notes'
                        notes=format_rag_context(retrieve_stem_passages(question,subject))
                        if notes:engine.chat.add_message(role='system',content=notes)
                        engine.chat.add_message(role='user',content=question)
                        async with asyncio.timeout(20):
                            async with model.chat(chat_ctx=engine.chat,conn_options=APIConnectOptions(max_retry=0,timeout=15)) as stream:
                                async for chunk in stream:
                                    if chunk.delta and chunk.delta.content:
                                        if first is None:first=(time.monotonic()-start)*1000
                                        text+=chunk.delta.content
                    board=calculation['result'] if calculation and calculation.get('verified') else ''
                    rows.append({'question':question,'language':language,'kind':kind,'pass':bool(verify(text+'\n'+board)),
                                 'spoken_text_key_match':bool(verify(text)),'verified_board_result':board,
                                 'first_token_ms':first,'answer':text})
                except Exception as exc:rows.append({'question':question,'pass':False,**error_info(exc)})
                print(name+': '+str(len(rows))+'/'+str(len(STEM_GROUND_TRUTH))+' '+str(rows[-1]['pass']),flush=True)
        finally:await model.aclose()
        times=[r['first_token_ms'] for r in rows if r.get('first_token_ms') is not None]
        result['models'].append({'model':name,'passed':sum(r['pass'] for r in rows),'total':len(rows),
            'llm_first_token_p50_ms':float(np.median(times)) if times else None,
            'llm_first_token_p95_ms':float(np.percentile(times,95)) if times else None,'rows':rows})
        (Path(__file__).resolve().parents[1]/'deliverables/native-model-comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps({m['model']:{k:v for k,v in m.items() if k!='rows'} for m in result['models']}),flush=True)
if __name__=='__main__':asyncio.run(main())
