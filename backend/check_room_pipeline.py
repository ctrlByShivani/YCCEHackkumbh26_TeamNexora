"""Exercise the actual engine over WebRTC with synthetic speech, never user recordings."""
import asyncio
import contextlib
import json
import re
import time
import uuid
from pathlib import Path

import aiohttp
import numpy as np
from livekit import api,rtc
from check_live_services import synthesize,error_info
from engine import VoiceEngine
from server import room_token

ROOT=Path(__file__).resolve().parents[1]

async def run(language,barge=False,noisy=False):
    sid=uuid.uuid4().hex
    room_name='anuvad-smoke-'+sid
    import os
    url=os.environ['LIVEKIT_URL']
    engine=VoiceEngine(sid,language,'Auto','')
    client=rtc.Room()
    source=rtc.AudioSource(16000,1,queue_size_ms=100)
    tasks=set();events=[];loud_frames=0;frames=0
    result={'language':language,'synthetic_speech':True,'audio_saved':False,'barge_in_test':barge,'synthetic_noise_test':noisy,'audible_ttfa':'NOT MEASURED','audible_cutoff':'NOT MEASURED'}

    @client.on('data_received')
    def data(packet):
        if packet.topic=='anuvad.events':
            try:events.append(json.loads(packet.data))
            except ValueError:pass

    @client.on('track_subscribed')
    def subscribed(track,publication,participant):
        if track.kind!=rtc.TrackKind.KIND_AUDIO:return
        async def receive():
            nonlocal loud_frames,frames
            async with contextlib.aclosing(rtc.AudioStream(track,sample_rate=16000,num_channels=1,capacity=100)) as stream:
                async for event in stream:
                    pcm=np.frombuffer(event.frame.data,dtype='<i2').astype(np.float64)
                    frames+=1
                    if len(pcm) and np.sqrt(np.mean(pcm*pcm))>100:loud_frames+=1
        task=asyncio.create_task(receive());tasks.add(task);task.add_done_callback(tasks.discard)

    async def feed(audio):
        data=audio+bytes(32000)
        for offset in range(0,len(data),640):
            chunk=data[offset:offset+640]
            await source.capture_frame(rtc.AudioFrame(chunk,16000,1,len(chunk)//2))
        await source.wait_for_playout()

    async def wait(predicate,timeout=35):
        async with asyncio.timeout(timeout):
            while not predicate():
                failures=[e for e in events if e['type']=='error']
                if failures:raise RuntimeError(failures[-1]['payload'].get('message','Voice engine reported an error.'))
                await asyncio.sleep(.02)

    try:
        first_text={'hi-IN':'बल और acceleration का संबंध एक छोटे वाक्य में समझाओ।','mr-IN':'बल आणि acceleration यांचे नाते दोन उदाहरणांनी समजावून सांग.','en-IN':'Explain the relationship between force and acceleration in one short sentence.'}[language]
        first=await synthesize(language,first_text)
        if noisy:
            from evaluate import mix_noise
            speech=np.frombuffer(first,dtype='<i2').astype(np.float64)/32768
            noise=np.random.default_rng(20261218).normal(0,.1,16000)
            mixed,details=mix_noise(speech,noise,10,20261218)
            first=(np.clip(mixed,-1,1)*32767).astype('<i2').tobytes()
            result['noise_provenance']='synthetic broadband noise, not recorded classroom noise'
            result['snr_db_measured']=details['snr_db_measured']
        second=await synthesize(language,'थांब, फक्त सूत्र सांग.') if barge else None
        await engine.start(url,room_token(sid,room_name,True))
        await client.connect(url,room_token(sid,room_name))
        track=rtc.LocalAudioTrack.create_audio_track('synthetic-test-microphone',source)
        await client.local_participant.publish_track(track,rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
        await client.local_participant.publish_data(json.dumps({'schema_version':1,'session_id':sid,'turn_id':0,'sequence':1,'type':'sync','payload':{}}).encode(),reliable=True,topic='anuvad.control')
        await feed(first)
        await wait(lambda:any(e['type']=='state' and e['payload'].get('state')=='speaking' for e in events) and loud_frames>0)
        speaking=next(e for e in events if e['type']=='state' and e['payload'].get('state')=='speaking')
        old_turn=speaking['turn_id']
        if barge:
            old_generation=engine.response
            await feed(second)
            await wait(lambda:any(e['type']=='interrupt' and e['turn_id']>old_turn for e in events))
            await wait(lambda:old_generation.done())
            result['old_generation_cancelled']=old_generation.cancelled()
            assert old_generation.cancelled(),'Speech-start did not cancel the active tutor generation.'
            await wait(lambda:any(e['type']=='transcript' and e['payload'].get('speaker')=='tutor' and e['payload'].get('final') and e['turn_id']>old_turn for e in events))
        else:
            await wait(lambda:any(e['type']=='transcript' and e['payload'].get('speaker')=='tutor' and e['payload'].get('final') for e in events))
        if language=='en-IN':
            second_question=await synthesize(language,'Now explain the Big-O time complexity of binary search in one short sentence.')
            await feed(second_question)
            await wait(lambda:any(e['type']=='transcript' and e['payload'].get('speaker')=='tutor' and e['payload'].get('final') and e['turn_id']>old_turn for e in events))
        result.update(status='PASS',received_audio_frames=frames,non_silent_audio_frames=loud_frames,student_final_utterances=sum(e['type']=='transcript' and e['payload'].get('speaker')=='student' and e['payload'].get('final',False) for e in events),tutor_final_utterances=sum(e['type']=='transcript' and e['payload'].get('speaker')=='tutor' and e['payload'].get('final',False) for e in events),visual_events=sum(e['type']=='visual' for e in events),interrupt_events=sum(e['type']=='interrupt' for e in events),actual_stage_timings=[e['payload'] for e in events if e['type']=='telemetry'])
        assert result['student_final_utterances'] and loud_frames,'No actual speech recognition or output audio was received.'
        detected=list(dict.fromkeys(e['payload'].get('subject') for e in events if e['type']=='context'))
        result['detected_subjects']=detected
        assert 'Physics' in detected,'The spoken physics question was not detected.'
        if language=='en-IN':
            spoken=' '.join(e['payload'].get('text','') for e in events if e['type']=='transcript' and e['payload'].get('speaker')=='tutor' and e['payload'].get('final'))
            assert not re.search(r'[\u0900-\u097f]',spoken),'English mode unexpectedly switched to Devanagari.'
            result['english_response_language_check']='PASS'
            assert 'Computer Science' in detected,'The mid-session subject switch was not detected.'
            result['automatic_subject_switch_check']='PASS'
    except Exception as exc:
        result.update(status='FAIL',**error_info(exc),received_audio_frames=frames,non_silent_audio_frames=loud_frames,event_types=[e['type'] for e in events][-30:])
    finally:
        for task in list(tasks):task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        await client.disconnect()
        await source.aclose()
        await engine.close()
        with contextlib.suppress(Exception):
            async with api.LiveKitAPI(timeout=aiohttp.ClientTimeout(total=10)) as lk:
                await lk.room.delete_room(api.DeleteRoomRequest(room=room_name))
    return result

async def main():
    results=[]
    for language,barge,noisy in [('hi-IN',False,False),('mr-IN',True,False),('en-IN',False,False),('hi-IN',False,True)]:
        result=await run(language,barge,noisy)
        results.append(result)
        (ROOT/'deliverables/room-pipeline-check.json').write_text(json.dumps({'kind':'real WebRTC transport with synthetic input; not handset/acoustic benchmark','results':results},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
        print(json.dumps(result,ensure_ascii=True),flush=True)

if __name__=='__main__':asyncio.run(main())
