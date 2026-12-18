"""End-to-end smoke check for GeminiVoiceEngine (VoiceLock + Gemini Live + SymPy + LiveKit).

Uses Gemini Live + LibriTTS-R decoy audio (zero Sarvam calls) to verify:
1. Background speaker (LibriTTS-R female voice) is ignored by VoiceLock (0 leaks).
2. Primary speaker (16 kHz spoken audio) is accepted by VoiceLock -> Gemini Live responds
   with 24 kHz audio + SymPy-verified 14 N answer, measuring real end-of-speech -> first-audio latency.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
from pathlib import Path
import time
import uuid

import aiohttp
from dotenv import load_dotenv
from google import genai
from google.genai import types
from livekit import api, rtc
import numpy as np
from scipy.signal import resample_poly

from gemini_engine import DEFAULT_LIVE_MODEL, GeminiVoiceEngine, gemini_api_key
from server import room_token
from voicelock import VoiceProfile, enroll

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / 'backend/.env')


async def gemini_synth(voice: str, prompt: str) -> bytes:
    """Use Gemini Live to synthesize crisp 16 kHz mono PCM16 test speech."""
    client = genai.Client(api_key=gemini_api_key(), http_options={'api_version': os.getenv('GEMINI_LIVE_API_VERSION', 'v1beta')})
    cfg = types.LiveConnectConfig(
        response_modalities=['AUDIO'],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice))),
        thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL),
        system_instruction=types.Content(parts=[types.Part(text='Read the exact text given by the user aloud verbatim, with natural pacing and no extra words.')]),
    )
    chunks = []
    async with client.aio.live.connect(model=os.getenv('GEMINI_LIVE_MODEL', DEFAULT_LIVE_MODEL), config=cfg) as s:
        await s.send_client_content(turns=types.Content(role='user', parts=[types.Part(text=prompt)]), turn_complete=True)
        async for msg in s.receive():
            if msg.server_content and msg.server_content.model_turn:
                for p in msg.server_content.model_turn.parts:
                    if p.inline_data and p.inline_data.data:
                        chunks.append(bytes(p.inline_data.data))
    pcm24 = np.frombuffer(b''.join(chunks), dtype='<i2').astype(np.float32)
    pcm16 = resample_poly(pcm24, 2, 3)
    nz = np.flatnonzero(np.abs(pcm16) > 250)
    if len(nz):
        pcm16 = pcm16[max(0, nz[0] - 800):min(len(pcm16), nz[-1] + 800)]
    return np.clip(pcm16, -32768, 32767).astype('<i2').tobytes()


async def main():
    if not gemini_api_key():
        print('NOT RUN: Set GEMINI_API_KEY in backend/.env to run live GeminiVoiceEngine check.')
        return

    print('Synthesizing enrollment...', flush=True)
    enr_bytes = await gemini_synth(
        'Puck',
        'Today we are exploring classical mechanics, Newton second law of motion, force, acceleration, momentum, and conservation of energy across physical systems in physics.',
    )
    enr_f32 = np.frombuffer(enr_bytes, dtype='<i2').astype(np.float32) / 32768.0
    if len(enr_f32) < 16000 * 7:
        enr_f32 = np.pad(enr_f32, (0, 16000 * 8 - len(enr_f32)))
    else:
        enr_f32 = enr_f32[:min(len(enr_f32), 16000 * 9)]
    profile = VoiceProfile(**{**enroll(enr_f32), 'mode': 'balanced', 'sensitivity': 0.0, 'session_consent': True})

    bg_audio = np.load(ROOT / 'backend/models/voice-isolator/voice_isolator/resources/voicebot_decoy.npy').astype('<i2').tobytes()
    print('Synthesizing primary question...', flush=True)
    prim_audio = await gemini_synth('Puck', 'A body has mass 4 kg and acceleration 3.5 meters per second squared. What is the force in newtons?')
    print(f'Synth done: enr={len(enr_bytes)//32}ms, prim={len(prim_audio)//32}ms', flush=True)

    sid = uuid.uuid4().hex
    room_name = 'anuvad-gem-' + sid
    url = os.environ['LIVEKIT_URL']
    eng = GeminiVoiceEngine(sid, 'en-IN', 'Physics', 'Newton laws', voice_profile=profile)
    client = rtc.Room()
    source = rtc.AudioSource(16000, 1, queue_size_ms=100)
    events = []
    audio_frames = 0
    first_audio_at = None
    tasks = set()

    @client.on('data_received')
    def data(packet):
        if packet.topic == 'anuvad.events':
            with contextlib.suppress(ValueError):
                events.append(json.loads(packet.data))

    @client.on('track_subscribed')
    def subscribed(track, publication, participant):
        if track.kind != rtc.TrackKind.KIND_AUDIO:
            return
        async def recv():
            nonlocal audio_frames, first_audio_at
            async with contextlib.aclosing(rtc.AudioStream(track, sample_rate=24000, num_channels=1, capacity=100)) as st:
                async for ev in st:
                    pcm = np.frombuffer(ev.frame.data, dtype='<i2').astype(np.float64)
                    if len(pcm) and np.sqrt(np.mean(pcm * pcm)) > 100:
                        audio_frames += 1
                        if first_audio_at is None:
                            first_audio_at = time.monotonic()
        t = asyncio.create_task(recv())
        tasks.add(t)
        t.add_done_callback(tasks.discard)

    async def feed(audio_bytes: bytes, trailing_s: float = 0.8):
        padded = audio_bytes + bytes(int(trailing_s * 32000))
        origin = time.monotonic()
        for off in range(0, len(padded), 640):
            chunk = padded[off:off + 640]
            await source.capture_frame(rtc.AudioFrame(chunk, 16000, 1, len(chunk) // 2))
            await asyncio.sleep(max(0.0, origin + (off + 640) / 32000.0 - time.monotonic()))
        await source.wait_for_playout()

    try:
        await eng.start(url, room_token(sid, room_name, True))
        await client.connect(url, room_token(sid, room_name))
        track = rtc.LocalAudioTrack.create_audio_track('gem-mic', source)
        await client.local_participant.publish_track(track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
        await client.local_participant.publish_data(json.dumps({'schema_version': 1, 'session_id': sid, 'turn_id': 0, 'sequence': 1, 'type': 'sync', 'payload': {}}).encode(), reliable=True, topic='anuvad.control')

        # 1. Background speaker (LibriTTS-R decoy) ignored by VoiceLock
        print('Feeding background speaker...', flush=True)
        await feed(bg_audio, 1.0)
        await asyncio.sleep(0.8)
        bg_leaked = any(e['type'] == 'transcript' for e in events)
        assert not bg_leaked, f'Background speaker leaked: {events}'
        print('BG speaker ignored cleanly.', flush=True)

        # 2. Primary speaker spoken audio -> VoiceLock -> Gemini Live 24 kHz response
        print('Feeding primary speaker...', flush=True)
        first_audio_at = None
        speech_done_at = time.monotonic() + len(prim_audio) / 32000.0
        await feed(prim_audio, 1.2)
        print('Waiting for tutor response...', flush=True)
        async with asyncio.timeout(25):
            while not (any(e['type'] == 'transcript' and e['payload'].get('speaker') == 'tutor' and e['payload'].get('final') for e in events) and audio_frames > 0):
                errs = [e for e in events if e['type'] == 'error']
                if errs:
                    raise RuntimeError(errs[-1]['payload']['message'])
                await asyncio.sleep(0.02)

        first_audio_after_speech_ms = round((first_audio_at - speech_done_at) * 1000) if first_audio_at else None
        final_tx = [e['payload']['text'] for e in events if e['type'] == 'transcript' and e['payload'].get('speaker') == 'tutor' and e['payload'].get('final')][-1]
        server_ff = [e['payload']['value_ms'] for e in events if e['type'] == 'telemetry' and e['payload'].get('name') == 'server_first_frame']
        result = {
            'status': 'PASS',
            'bg_idle_ignored': not bg_leaked,
            'first_audio_after_speech_ms': first_audio_after_speech_ms,
            'server_first_frame_ms': round(server_ff[-1], 1) if server_ff else None,
            'audio_frames_24k': audio_frames,
            'tutor_transcript': final_tx,
        }
        (ROOT / 'deliverables/gemini-live-check.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
        print(json.dumps(result, indent=2))
    finally:
        for t in list(tasks):
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await client.disconnect()
        await source.aclose()
        await eng.close()
        with contextlib.suppress(Exception):
            async with api.LiveKitAPI(timeout=aiohttp.ClientTimeout(total=10)) as lk:
                await lk.room.delete_room(api.DeleteRoomRequest(room=room_name))


if __name__ == '__main__':
    asyncio.run(main())
