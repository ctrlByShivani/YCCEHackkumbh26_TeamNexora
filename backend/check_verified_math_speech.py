"""Real RTC/TTS check: speak a CAS result without calling the answer LLM.
Injects a text question, so this is not an STT or acoustic latency measurement.
"""
import asyncio,contextlib,json,time,uuid,sys,traceback
from pathlib import Path
import numpy as np
from livekit import rtc,api
from engine import VoiceEngine
from server import room_token
from check_live_services import error_info
import os

async def main():
    sid=uuid.uuid4().hex;name='anuvad-math-'+sid
    e=VoiceEngine(sid,'en-IN','Maths','arithmetic')
    client=rtc.Room();tasks=set();events=[];non_silent=0
    result={'kind':'real RTC decoded audio; text-injected calculation, not STT/acoustic benchmark'}
    @client.on('data_received')
    def data(packet):
        if packet.topic=='anuvad.events':events.append(json.loads(packet.data))
    @client.on('track_subscribed')
    def subscribed(track,pub,participant):
        async def receive():
            nonlocal non_silent
            async with contextlib.aclosing(rtc.AudioStream(track,sample_rate=16000,num_channels=1)) as stream:
                async for event in stream:
                    pcm=np.frombuffer(event.frame.data,dtype='<i2').astype(float)
                    if len(pcm) and np.sqrt(np.mean(pcm*pcm))>100:non_silent+=1
        t=asyncio.create_task(receive());tasks.add(t);t.add_done_callback(tasks.discard)
    try:
        async with asyncio.timeout(45):
            await e.start(os.environ['LIVEKIT_URL'],room_token(sid,name,True))
            await client.connect(os.environ['LIVEKIT_URL'],room_token(sid,name))
            class NoAnswerLLM:
                def chat(self,**kw):raise AssertionError('The LLM must not rewrite verified numbers')
                async def aclose(self):pass
            concept='--concept' in sys.argv
            if not concept:await e.llm.aclose();e.llm=NoAnswerLLM()
            submitted=time.monotonic()
            await e._process_student_turn('Explain the relationship between force and acceleration in one short sentence.' if concept else 'What is (83 * 17 - 11) / 4?',1.0,False)
            await e.response
            await asyncio.sleep(.5)
            answer=next(x['payload']['text'] for x in events if x['type']=='transcript' and x['payload'].get('speaker')=='tutor' and x['payload'].get('final'))
            assert (concept or '350' in answer) and non_silent>0
            result.update(status='PASS',actual_answer=answer,non_silent_decoded_frames=non_silent,answer_llm_called=concept,
                          measured_stages=[x['payload'] for x in events if x['type']=='telemetry'])
    except Exception as exc:result.update(status='FAIL',**error_info(exc),engine_error_types=e.failure_types)
    finally:
        for t in list(tasks):t.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        await client.disconnect();await e.close()
        with contextlib.suppress(Exception):
            async with api.LiveKitAPI() as lk:await lk.room.delete_room(api.DeleteRoomRequest(room=name))
    path=Path(__file__).resolve().parents[1]/('deliverables/concept-speech-check.json' if '--concept' in sys.argv else 'deliverables/verified-math-speech-check.json')
    path.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');print(json.dumps(result))
if __name__=='__main__':asyncio.run(main())
