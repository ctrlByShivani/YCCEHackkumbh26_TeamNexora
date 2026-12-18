"""Real, bounded provider checks. Synthetic smoke audio is never an evaluation corpus."""
from __future__ import annotations
import asyncio
import contextlib
import json
import logging
import os
from pathlib import Path
import re
import time

import aiohttp
from dotenv import load_dotenv
from livekit import api,rtc
from livekit.agents import APIConnectOptions,llm,stt
from livekit.plugins import sarvam

ROOT=Path(__file__).resolve().parents[1]
load_dotenv(ROOT/'backend/.env')
logging.disable(logging.CRITICAL)
OPTIONS=APIConnectOptions(max_retry=0,timeout=15)
RESULT={'kind':'actual provider connectivity and synthetic streaming smoke; not acoustic evaluation','checks':{},'audible_ttfa':'NOT MEASURED','audible_cutoff':'NOT MEASURED'}

def error_info(exc):
    if isinstance(exc,BaseExceptionGroup):exc=exc.exceptions[0]
    text=str(exc)
    for key in ('LIVEKIT_API_SECRET','LIVEKIT_API_KEY','SARVAM_API_KEY'):
        value=os.getenv(key)
        if value:text=text.replace(value,'[redacted]')
    text=re.sub(r'eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+','[redacted JWT]',text)
    return {'error_type':type(exc).__name__,'status_code':getattr(exc,'status_code',None),'message':text[:400]}

def save():
    (ROOT/'deliverables/live-services-check.json').write_text(json.dumps(RESULT,ensure_ascii=False,indent=2)+'\n',encoding='utf8')

async def check(name,operation):
    started=time.monotonic()
    try:
        async with asyncio.timeout(35):value=await operation()
        RESULT['checks'][name]={'status':'PASS','check_elapsed_ms':round((time.monotonic()-started)*1000),**value}
    except Exception as exc:
        RESULT['checks'][name]={'status':'FAIL','check_elapsed_ms':round((time.monotonic()-started)*1000),**error_info(exc)}
    save()
    print(name+': '+RESULT['checks'][name]['status'],flush=True)

async def livekit_control():
    async with api.LiveKitAPI(timeout=aiohttp.ClientTimeout(total=15)) as client:
        response=await client.room.list_rooms(api.ListRoomsRequest())
        return {'real_room_api_authenticated':True,'visible_room_count':len(response.rooms)}

async def firebase():
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    def request():
        credentials=service_account.Credentials.from_service_account_file(os.environ['GOOGLE_APPLICATION_CREDENTIALS'],scopes=['https://www.googleapis.com/auth/firebase','https://www.googleapis.com/auth/identitytoolkit'])
        with AuthorizedSession(credentials) as session:
            response=session.get(f"https://identitytoolkit.googleapis.com/admin/v2/projects/{os.environ['FIREBASE_PROJECT_ID']}/defaultSupportedIdpConfigs/google.com",timeout=15)
            response.raise_for_status()
            assert response.json().get('enabled'),'Google sign-in provider is disabled.'
        return {'admin_credentials_authenticated':True,'google_provider_enabled':True,'student_sign_in':'requires actual user account selection'}
    return await asyncio.to_thread(request)

async def llm_check():
    model=sarvam.LLM(model='sarvam-105b',reasoning_effort='none',max_tokens=16)
    context=llm.ChatContext()
    context.add_message(role='user',content='Reply with just the single word OK. This is a connectivity test.')
    text='';chunks=0
    try:
        async with model.chat(chat_ctx=context,conn_options=OPTIONS) as stream:
            async for event in stream:
                if event.delta and event.delta.content:text+=event.delta.content;chunks+=1
        assert text.strip(),'The model returned no text.'
        return {'model':'sarvam-105b','text_chunks':chunks,'nonempty_response':True}
    finally:await model.aclose()

async def synthesize(language,text):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as session:
        model=sarvam.TTS(model='bulbul:v4-flash',speaker=os.getenv('SARVAM_SPEAKER','shubh_enhi_ads'),target_language_code=language,speech_sample_rate=16000,output_audio_codec='linear16',http_session=session,min_buffer_size=30,max_chunk_length=100)
        frames=[]
        try:
            async with model.stream(conn_options=OPTIONS) as stream:
                stream.push_text(text);stream.end_input()
                async for event in stream:
                    assert event.frame.sample_rate==16000 and event.frame.num_channels==1
                    frames.append(event.frame.data.tobytes())
            assert frames,'TTS returned no audio frames.'
            return b''.join(frames)
        finally:await model.aclose()

async def stt_check(language,audio):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as session:
        model=sarvam.STTRealtime(model='saaras:v4',language=language,mode='codemix',stream_type='fast',keyterms=['force','acceleration'],vad_sot_threshold=.6,vad_min_silence_ms=400,vad_min_speech_ms=180,http_session=session)
        final=[];partial=0
        try:
            async with model.stream(conn_options=OPTIONS) as stream:
                async def send():
                    signal=audio+bytes(16000*2)
                    origin=time.monotonic()
                    for offset in range(0,len(signal),640):
                        chunk=signal[offset:offset+640]
                        stream.push_frame(rtc.AudioFrame(chunk,16000,1,len(chunk)//2))
                        await asyncio.sleep(max(0,origin+(offset+640)/32000-time.monotonic()))
                    stream.end_input()
                async def receive():
                    nonlocal partial
                    async for event in stream:
                        if event.type==stt.SpeechEventType.INTERIM_TRANSCRIPT:partial+=1
                        if event.type==stt.SpeechEventType.FINAL_TRANSCRIPT and event.alternatives:final.append(event.alternatives[0].text)
                await asyncio.gather(send(),receive())
            assert any(t.strip() for t in final),'STT produced no final transcript.'
            return {'model':'saaras:v4','language':language,'partial_events':partial,'final_events':len(final),'synthetic_test_transcript':' '.join(final),'keyterms_sent':True}
        finally:await model.aclose()

async def main():
    # Private in-memory audio is kept out of every serialized report.
    await asyncio.gather(check('firebase',firebase),check('livekit_control',livekit_control),check('sarvam_llm',llm_check))
    for language,text in [('hi-IN','बल और acceleration का संबंध समझाओ।'),('mr-IN','बल आणि acceleration यांचा संबंध समजावून सांग.')]:
        async def operation():
            audio=await synthesize(language,text)
            audio_cache[language]=audio
            return {'model':'bulbul:v4-flash','language':language,'pcm_bytes':len(audio),'sample_rate':16000,'synthetic_audio':True,'audio_retained_on_disk':False}
        await check('sarvam_tts_'+language,operation)
        if language in audio_cache:
            await check('sarvam_stt_'+language,lambda:stt_check(language,audio_cache[language]))
        elif RESULT['checks']['sarvam_tts_'+language].get('status_code') in (401,403):
            RESULT['checks']['sarvam_stt_'+language]={'status':'NOT RUN','reason':'TTS authentication failed; no synthetic input audio.'}
    save()
    print(json.dumps(RESULT,ensure_ascii=True,indent=2),flush=True)

audio_cache={}
if __name__=='__main__':asyncio.run(main())
