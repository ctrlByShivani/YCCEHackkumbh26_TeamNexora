"""Actual RTC echo replay + double-talk regression. Synthetic, RAM-only audio.
This measures decoded RTC/control behavior, not handset acoustic cutoff.
"""
import asyncio,contextlib,json,time,uuid
from pathlib import Path
import numpy as np
from livekit import rtc,api
from engine import VoiceEngine
from server import room_token
from check_live_services import synthesize,error_info
from check_voicelock_live_room import synth
import os

async def main():
    sid=uuid.uuid4().hex;name='anuvad-echo-'+sid
    e=VoiceEngine(sid,'en-IN','Physics','')
    client=rtc.Room();source=rtc.AudioSource(16000,1,queue_size_ms=100)
    queue=asyncio.Queue(maxsize=100);tasks=set();events=[];student=None;position=0;injected=None
    result={'kind':'real RTC synthetic echo replay and double-talk; no physical handset measurement'}
    candidates=[];recognized=[]
    original_replay_check=e.looks_like_playback
    def traced_replay_check(text):
        matched=original_replay_check(text)
        recognized.append({'text':text,'matched':matched,'correlation':e.echo_guard.correlation,'echo_segment':e.echo_segment})
        return matched
    e.looks_like_playback=traced_replay_check
    original_start=e.speech_start
    def traced_start(*args,**kwargs):
        candidates.append({'phase':e.phase,'echo':e.current_echo,'correlation':e.echo_guard.correlation,
                           'confirmed':kwargs.get('confirmed',False),'pending':e.pending_barge})
        return original_start(*args,**kwargs)
    e.speech_start=traced_start
    @client.on('data_received')
    def data(packet):
        if packet.topic=='anuvad.events':events.append((time.monotonic(),json.loads(packet.data)))
    @client.on('track_subscribed')
    def subscribed(track,pub,participant):
        async def receive():
            async with contextlib.aclosing(rtc.AudioStream(track,sample_rate=16000,num_channels=1,frame_size_ms=20,capacity=100)) as stream:
                async for event in stream:
                    item=(time.monotonic()+.16,bytes(event.frame.data))
                    if queue.full():queue.get_nowait()
                    queue.put_nowait(item)
        t=asyncio.create_task(receive());tasks.add(t);t.add_done_callback(tasks.discard)
    async def replay():
        nonlocal position,injected
        rng=np.random.default_rng(42)
        pending=None;next_tick=time.monotonic()
        while True:
            # A microphone keeps delivering a clock and student speech even
            # when the tutor ends. Tying capture to remote packets would lose
            # the rest of an interruption and never deliver endpoint silence.
            if pending is None:
                with contextlib.suppress(asyncio.QueueEmpty):pending=queue.get_nowait()
            pcm=bytes(640)
            if pending is not None and pending[0]<=time.monotonic():
                _,pcm=pending;pending=None
            echo=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768*.4
            echo+=rng.normal(0,.0001,len(echo))
            if student is not None and position<len(student):
                if injected is None:injected=time.monotonic()
                count=min(len(echo),len(student)-position)
                echo[:count]+=student[position:position+count];position+=count
            raw=(np.clip(echo,-1,1)*32767).astype('<i2').tobytes()
            await source.capture_frame(rtc.AudioFrame(raw,16000,1,len(raw)//2))
            next_tick+=.02
            await asyncio.sleep(max(0,next_tick-time.monotonic()))
    async def wait(predicate,seconds=35):
        async with asyncio.timeout(seconds):
            while not predicate():
                if e.failure_types:raise RuntimeError('Engine reported a stream failure')
                await asyncio.sleep(.02)
    try:
        async with asyncio.timeout(110):
            question_audio=await synth('shubh_en_ads','en-IN','Stop, explain the formula for momentum in one short sentence.')
            student=np.frombuffer(question_audio,dtype='<i2').astype(np.float32)/32768
            held_student=student;student=None
            await e.start(os.environ['LIVEKIT_URL'],room_token(sid,name,True))
            await client.connect(os.environ['LIVEKIT_URL'],room_token(sid,name))
            track=rtc.LocalAudioTrack.create_audio_track('synthetic-echo-microphone',source)
            await client.local_participant.publish_track(track,rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
            t=asyncio.create_task(replay());tasks.add(t)
            print('Testing actual RTC echo-only replay',flush=True)
            await e._process_student_turn('Explain the relationship between force and acceleration in one short sentence.',1.0,False)
            await e.response;await asyncio.sleep(1.0)
            initial_interrupts=[v for _,v in events if v['type']=='interrupt']
            initial_students=[v for _,v in events if v['type']=='transcript' and v['payload'].get('speaker')=='student' and v['payload'].get('final')]
            assert len(initial_interrupts)==0,'Tutor echo interrupted its own generation'
            assert len(initial_students)==1,'Echo leaked into an accepted student transcript'
            assert e.echo_guard.filtered_frames>5,'The real playback-reference detector did not run'
            result['echo_only_no_interrupt']=True;result['echo_only_no_extra_student_turn']=True
            print('Testing genuine double-talk during echo replay',flush=True)
            await e._process_student_turn('Explain Newton second law using three examples in detail.',1.0,False)
            old=e.response;before=len(events)
            await wait(lambda:any(v['type']=='state' and v['payload'].get('state')=='speaking' for _,v in events[before:]))
            await asyncio.sleep(.35)
            student=held_student
            await wait(lambda:any(v['type']=='interrupt' for _,v in events[before:]))
            await wait(lambda:old.done())
            assert old.cancelled(),'Double-talk did not cancel the previous generation'
            received=next(t for t,v in events[before:] if v['type']=='interrupt')
            result.update(status='PASS',double_talk_cancelled=True,decoded_replay_to_control_ms=(received-injected)*1000,
                          confirmation_under_2500ms=received-injected<2.5,echo_matched_frames=e.echo_guard.filtered_frames,
                          physical_cutoff='NOT MEASURED; client reversible mute is a separate path')
    except asyncio.CancelledError:
        result.update(status='FAIL',message='Tutor echo cancelled the response',engine_error_types=e.failure_types,
                      echo_matched_frames=e.echo_guard.filtered_frames,echo_correlation=e.echo_guard.correlation)
    except Exception as exc:result.update(status='FAIL',**error_info(exc),engine_error_types=e.failure_types,echo_matched_frames=e.echo_guard.filtered_frames,echo_correlation=e.echo_guard.correlation)
    finally:
        if result.get('status')!='PASS':
            result['speech_candidates']=candidates[-16:]
            result['synthetic_recognized']=recognized[-16:]
            result['synthetic_student_events']=[v['payload'] for _,v in events if v['type']=='transcript' and v['payload'].get('speaker')=='student'][-8:]
        for t in list(tasks):t.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        await client.disconnect();await source.aclose();await e.close()
        with contextlib.suppress(Exception):
            async with api.LiveKitAPI() as lk:await lk.room.delete_room(api.DeleteRoomRequest(room=name))
    path=Path(__file__).resolve().parents[1]/'deliverables/echo-loopback-check.json'
    path.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');print(json.dumps(result),flush=True)
if __name__=='__main__':asyncio.run(main())
