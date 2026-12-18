import asyncio,json,time
from pathlib import Path
from livekit.agents import APIConnectOptions
from livekit.plugins import sarvam
import server
from engine import VoiceEngine
from check_live_services import error_info
async def main():
    engine=VoiceEngine('provider-probe','en-IN','Physics','')
    await engine.source.aclose()
    engine.chat.add_message(role='user',content='Explain Newton second law in one concise sentence.')
    records=[]
    for name in ('sarvam-105b','gemma4'):
        model=sarvam.LLM(model=name,max_tokens=80,reasoning_effort='none')
        start=time.monotonic();length=0
        try:
            async with asyncio.timeout(15):
                async with model.chat(chat_ctx=engine.chat,conn_options=APIConnectOptions(max_retry=0,timeout=12)) as stream:
                    async for part in stream:
                        if part.delta and part.delta.content:length+=len(part.delta.content)
            records.append({'model':name,'status':'PASS','reply_chars':length,'request_ms':(time.monotonic()-start)*1000})
        except Exception as exc:records.append({'model':name,'status':'FAIL',**error_info(exc)})
        finally:await model.aclose()
    path=Path(__file__).resolve().parents[1]/'deliverables/answer-service-probe.json'
    path.write_text(json.dumps(records,indent=2)+'\n',encoding='utf8');print(json.dumps(records))
asyncio.run(main())
