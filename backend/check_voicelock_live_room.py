"""End-to-end live WebRTC + LiveKit + Sarvam + VoiceLock + SymPy verification smoke test.

Tests real streaming over LiveKit RTC room with distinct synthetic Bulbul v4 Flash speakers:
1. Background speaker alone -> strictly ignored (0 transcripts, 0 tutor answers).
2. Primary student physics calculation -> accepted, SymPy verified (12 N), real tutor audio + visual.
3. Background speaker while tutor is speaking -> tutor generation is NOT cancelled.
4. Primary student genuine barge-in while tutor is speaking -> cancels old turn and completes new turn.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
from pathlib import Path
import re
import time
import uuid

import aiohttp
from dotenv import load_dotenv
from livekit import api, rtc
from livekit.agents import APIConnectOptions
from livekit.plugins import sarvam
import numpy as np

from check_live_services import error_info
from engine import VoiceEngine
from server import room_token
from voicelock import VoiceProfile, enroll
from native_tts import NativeTTS

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / 'backend/.env')


async def synth(speaker: str, language: str, text: str) -> bytes:
    print('Synthesizing licensed-provider test fixture: '+speaker,flush=True)
    opts = APIConnectOptions(max_retry=1, timeout=25)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as session:
        model = NativeTTS(session,os.environ['SARVAM_API_KEY'],language,speaker)
        frames = []
        try:
            async with asyncio.timeout(35):
                async with model.stream() as s:
                    s.push_text(text)
                    s.end_input()
                    async for ev in s:
                        frames.append(ev.frame.data.tobytes())
            return b''.join(frames)
        finally:
            await model.aclose()


async def main():
    sid = uuid.uuid4().hex
    room_name = 'anuvad-vl-' + sid
    url = os.environ['LIVEKIT_URL']

    enr_bytes = await synth(
        'shubh_en_ads', 'en-IN',
        'Today we are exploring classical mechanics, Newton second law of motion, force, acceleration, momentum, and conservation of energy across physical systems.',
    )
    enr_f32 = np.frombuffer(enr_bytes, dtype='<i2').astype(np.float32) / 32768.0
    if len(enr_f32) < 16000 * 7:
        enr_f32 = np.pad(enr_f32, (0, 16000 * 8 - len(enr_f32)))
    else:
        enr_f32 = enr_f32[:min(len(enr_f32), 16000 * 9)]
    profile_dict = enroll(enr_f32)
    profile = VoiceProfile(**{**profile_dict, 'mode': 'balanced', 'sensitivity': 0.0, 'session_consent': True})

    bg_idle = await synth('aparna_en_edtech', 'en-IN', 'Excuse me, can someone pass the notebook from that desk over there?')
    bg_male = await synth('ashwin_en_sports', 'en-IN', 'What time does the bus leave after school today?')
    prim_q = await synth('shubh_en_ads', 'en-IN', 'A body has mass 4 kg and acceleration 3 meters per second squared. What is the force in newtons?')
    prim_long_setup = await synth('shubh_en_ads', 'en-IN', 'Explain Newton second law of motion with three everyday examples in detail.')
    prim_barge = await synth('shubh_en_ads', 'en-IN', 'Stop, just tell me the formula for momentum.')

    engine = VoiceEngine(sid, 'en-IN', 'Physics', 'Newton laws', voice_profile=profile)
    client = rtc.Room()
    source = rtc.AudioSource(16000, 1, queue_size_ms=100)
    tasks = set()
    events = []
    loud_frames = 0
    result = {'kind': 'live WebRTC room with real VoiceLock + Sarvam + SymPy', 'checks': {}}

    @client.on('data_received')
    def data(packet):
        if packet.topic == 'anuvad.events':
            try:
                events.append(json.loads(packet.data))
            except ValueError:
                pass

    @client.on('track_subscribed')
    def subscribed(track, publication, participant):
        if track.kind != rtc.TrackKind.KIND_AUDIO:
            return
        async def receive():
            nonlocal loud_frames
            async with contextlib.aclosing(rtc.AudioStream(track, sample_rate=16000, num_channels=1, capacity=100)) as stream:
                async for ev in stream:
                    pcm = np.frombuffer(ev.frame.data, dtype='<i2').astype(np.float64)
                    if len(pcm) and np.sqrt(np.mean(pcm * pcm)) > 100:
                        loud_frames += 1
        t = asyncio.create_task(receive())
        tasks.add(t)
        t.add_done_callback(tasks.discard)

    async def feed(audio_bytes: bytes, trailing_silence_s: float = 1.0):
        padded = audio_bytes + bytes(int(trailing_silence_s * 32000))
        origin = time.monotonic()
        for off in range(0, len(padded), 640):
            chunk = padded[off:off + 640]
            await source.capture_frame(rtc.AudioFrame(chunk, 16000, 1, len(chunk) // 2))
            await asyncio.sleep(max(0.0, origin + (off + 640) / 32000.0 - time.monotonic()))
        await source.wait_for_playout()

    async def wait(pred, timeout=35):
        async with asyncio.timeout(timeout):
            while not pred():
                errs = [e for e in events if e['type'] == 'error']
                if errs:
                    raise RuntimeError(errs[-1]['payload'].get('message', 'Engine error'))
                await asyncio.sleep(0.02)

    try:
        print('Connecting real VoiceLock WebRTC room',flush=True)
        await engine.start(url, room_token(sid, room_name, True))
        await client.connect(url, room_token(sid, room_name))
        track = rtc.LocalAudioTrack.create_audio_track('voicelock-mic', source)
        await client.local_participant.publish_track(track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
        await client.local_participant.publish_data(json.dumps({'schema_version': 1, 'session_id': sid, 'turn_id': 0, 'sequence': 1, 'type': 'sync', 'payload': {}}).encode(), reliable=True, topic='anuvad.control')

        # 1. Background speaker while idle -> strictly ignored
        print('Testing background-only rejection',flush=True)
        await feed(bg_idle, 1.2)
        await asyncio.sleep(1.0)
        bg_tx = [e for e in events if e['type'] == 'transcript']
        result['checks']['bg_idle_ignored'] = len(bg_tx) == 0
        assert len(bg_tx) == 0, f'Background speech leaked into transcript: {bg_tx}'

        # 2. Primary student physics calculation -> SymPy 12 N verified answer
        print('Testing verified student calculation',flush=True)
        await feed(prim_q, 1.2)
        await wait(lambda: any(e['type'] == 'transcript' and e['payload'].get('speaker') == 'tutor' and e['payload'].get('final') for e in events))
        tutor_1 = next(e['payload']['text'] for e in reversed(events) if e['type'] == 'transcript' and e['payload'].get('speaker') == 'tutor' and e['payload'].get('final'))
        result['checks']['primary_physics_12N'] = bool(re.search(r'\b12\b|twelve', tutor_1, re.I))
        result['checks']['tutor_1_answer'] = tutor_1
        assert result['checks']['primary_physics_12N'], f'Expected 12 N in tutor response: {tutor_1}'

        # 3. Trigger long tutor answer, then feed background speaker while AI speaks -> must NOT cancel
        print('Testing background speech during tutor output',flush=True)
        await feed(prim_long_setup, 1.2)
        await wait(lambda: sum(1 for e in events if e['type'] == 'state' and e['payload'].get('state') == 'speaking') >= 2)
        active_gen = engine.response
        speaking_turn = [e['turn_id'] for e in events if e['type'] == 'state' and e['payload'].get('state') == 'speaking'][-1]
        await feed(bg_male, 0.4)
        not_cancelled_by_bg = active_gen is not None and not active_gen.cancelled()
        result['checks']['bg_during_ai_no_cancel'] = not_cancelled_by_bg
        assert not_cancelled_by_bg, 'Background male speaker falsely cancelled active tutor response!'

        # 4. Now if tutor still speaking (or start another if finished), genuine primary barge-in
        print('Testing genuine student interruption',flush=True)
        if active_gen.done():
            await feed(prim_long_setup, 1.0)
            await wait(lambda: [e['turn_id'] for e in events if e['type'] == 'state' and e['payload'].get('state') == 'speaking'][-1] > speaking_turn)
            active_gen = engine.response
            speaking_turn = [e['turn_id'] for e in events if e['type'] == 'state' and e['payload'].get('state') == 'speaking'][-1]

        t_barge_start = time.monotonic()
        await feed(prim_barge, 1.0)
        await wait(lambda: any(e['type'] == 'interrupt' and e['turn_id'] > speaking_turn for e in events))
        await wait(lambda: active_gen.done())
        result['checks']['genuine_barge_cancelled'] = active_gen.cancelled()
        assert active_gen.cancelled(), 'Primary student barge-in did not cancel old generation!'
        await wait(lambda: any(e['type'] == 'transcript' and e['payload'].get('speaker') == 'tutor' and e['payload'].get('final') and e['turn_id'] > speaking_turn for e in events))
        result['checks']['loud_audio_frames'] = loud_frames
        result['checks']['voice_stats_events'] = [e['payload'] for e in events if e['type'] == 'voice_stats'][-3:]
        result['status'] = 'PASS'
    except Exception as exc:
        result['status'] = 'FAIL'
        result['error'] = error_info(exc)
        result['engine_error_types']=engine.failure_types
        result['synthetic_student_transcripts']=[e['payload'].get('text') for e in events if e['type']=='transcript' and e['payload'].get('speaker')=='student' and e['payload'].get('final')]
    finally:
        for t in list(tasks):
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await client.disconnect()
        await source.aclose()
        await engine.close()
        with contextlib.suppress(Exception):
            async with api.LiveKitAPI(timeout=aiohttp.ClientTimeout(total=10)) as lk:
                await lk.room.delete_room(api.DeleteRoomRequest(room=room_name))

    (ROOT / 'deliverables/voicelock-live-room-check.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(json.dumps(result, ensure_ascii=True, indent=2), flush=True)


if __name__ == '__main__':
    try:asyncio.run(main())
    except Exception as exc:
        result={'kind':'live WebRTC room with real VoiceLock + Sarvam + SymPy','status':'FAIL','stage':'fixture preparation or enrollment','error':error_info(exc)}
        (ROOT/'deliverables/voicelock-live-room-check.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
        print(json.dumps(result),flush=True)
        raise SystemExit(1) from None
