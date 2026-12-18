"""Small real-model accuracy probes and synthetic noise tests; not the official corpus."""
import asyncio
import json
import re
from pathlib import Path
import numpy as np
from livekit.agents import llm,APIConnectOptions
from livekit.plugins import sarvam
from check_live_services import error_info
from engine import VoiceEngine
from evaluate import count_silero_triggers
from stem import detect_subject

ROOT=Path(__file__).resolve().parents[1]
CASES=[
 ('Physics','A body has mass 2 kg and acceleration 3 meters per second squared. What is the force in newtons?',lambda s:bool(re.search(r'\b6\b|six',s,re.I)) and 'newton' in s.casefold()),
 ('Maths','What is the derivative of x squared with respect to x? Answer briefly.',lambda s:bool(re.search(r'2\s*\*?\s*x|two (times )?x',s,re.I))),
 ('Chemistry','What is the chemical formula of a water molecule?',lambda s:bool(re.search(r'H[2₂]O',s,re.I))),
 ('Computer Science','What is the Big-O time complexity of binary search?',lambda s:'log' in s.casefold()),
]

async def main():
    results={'scope':'four known-answer real-model smoke checks and synthetic noise-only VAD; not broad STEM or classroom evaluation','accuracy':[]}
    model=sarvam.LLM(model='sarvam-105b',reasoning_effort='none',max_tokens=150)
    try:
        for expected,question,verify in CASES:
            engine=VoiceEngine('accuracy-smoke','en-IN','Auto','')
            await engine.source.aclose()
            engine.chat.add_message(role='user',content=question)
            text=''
            try:
                async with model.chat(chat_ctx=engine.chat,conn_options=APIConnectOptions(max_retry=0,timeout=15)) as stream:
                    async for chunk in stream:
                        if chunk.delta and chunk.delta.content:text+=chunk.delta.content
                subject,_=detect_subject(question)
                passed=verify(text) and subject==expected and not re.search(r'[\u0900-\u097f]',text)
                results['accuracy'].append({'expected_subject':expected,'detected_subject':subject,'question':question,'actual_answer':text,'status':'PASS' if passed else 'FAIL'})
            except Exception as exc:results['accuracy'].append({'expected_subject':expected,'status':'FAIL',**error_info(exc)})
        rng=np.random.default_rng(20261218)
        t=np.arange(16000*12)/16000
        noise=.025*rng.normal(size=len(t))+.04*np.sin(2*np.pi*65*t)+.015*np.sin(2*np.pi*130*t)
        for offset in [16000,52000,111000]:noise[offset:offset+240]+=.25*np.hanning(240)*rng.normal(size=240)
        results['noise_only']={'duration_seconds':12,'source':'synthetic fan hum, broadband noise and keyboard-like transients','seed':20261218,'legacy_silero_starts':await count_silero_triggers(noise,'legacy'),'classroom_silero_starts':await count_silero_triggers(noise,'classroom'),'real_classroom_noise':'NOT TESTED'}
    finally:await model.aclose()
    (ROOT/'deliverables/accuracy-noise-check.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps(results,ensure_ascii=True,indent=2))

if __name__=='__main__':asyncio.run(main())
