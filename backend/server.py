from __future__ import annotations
import asyncio
import contextlib
import os
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import firebase_admin
from firebase_admin import auth as firebase_auth
from dotenv import load_dotenv
from fastapi import FastAPI, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import PlainTextResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from livekit import api
from pydantic import BaseModel, Field
from voicelock import VoiceProfile

load_dotenv(Path(__file__).with_name('.env'))
required = ['SARVAM_API_KEY','LIVEKIT_URL','LIVEKIT_API_KEY','LIVEKIT_API_SECRET','FIREBASE_PROJECT_ID','GOOGLE_APPLICATION_CREDENTIALS']
def active_voice_provider() -> str:
    mode = os.getenv('VOICE_PROVIDER', 'auto').strip().lower()
    has_gemini = bool(os.getenv('GEMINI_API_KEY') or os.getenv('GOOGLE_API_KEY'))
    if mode == 'gemini_live':
        return 'gemini_live'
    if mode == 'sarvam':
        return 'sarvam'
    return 'gemini_live' if has_gemini else 'sarvam'

def missing_config():
    provider = active_voice_provider()
    base_req = ['LIVEKIT_URL','LIVEKIT_API_KEY','LIVEKIT_API_SECRET','FIREBASE_PROJECT_ID','GOOGLE_APPLICATION_CREDENTIALS']
    keys = base_req if provider == 'gemini_live' else required
    missing=[key for key in keys if not os.getenv(key)]
    if provider == 'gemini_live' and not (os.getenv('GEMINI_API_KEY') or os.getenv('GOOGLE_API_KEY')):
        missing.append('GEMINI_API_KEY')
    if os.getenv('GOOGLE_APPLICATION_CREDENTIALS') and not Path(os.environ['GOOGLE_APPLICATION_CREDENTIALS']).is_file():
        missing.append('GOOGLE_APPLICATION_CREDENTIALS_FILE')
    if os.getenv('LIVEKIT_URL') and not os.environ['LIVEKIT_URL'].startswith('wss://'):
        missing.append('LIVEKIT_WSS_URL')
    return missing

sessions: dict[str,dict] = {}
jobs: dict[str,dict] = {}
requests: dict[str,deque] = defaultdict(deque)
lock=asyncio.Lock()
security=HTTPBearer(auto_error=False)

async def close_session(sid: str):
    async with lock:
        record=sessions.pop(sid,None)
    if record is None:
        return
    await record['engine'].close()
    with contextlib.suppress(Exception):
        async with api.LiveKitAPI() as client:
            await client.room.delete_room(api.DeleteRoomRequest(room=record['room']))

async def reaper():
    while True:
        await asyncio.sleep(5)
        for sid,record in list(sessions.items()):
            if time.monotonic()>=record['deadline'] or record.get('engine') and record['engine'].closed:
                await close_session(sid)
        cutoff=time.monotonic()-3600
        for run,job in list(jobs.items()):
            if job['created']<cutoff:
                jobs.pop(run,None)
        for uid,queue in list(requests.items()):
            if not queue or queue[-1]<time.monotonic()-120:
                requests.pop(uid,None)

@asynccontextmanager
async def lifespan(app):
    from audio_config import load_voice_vad
    await asyncio.to_thread(load_voice_vad)
    from voicelock import preload
    await asyncio.to_thread(preload)
    task=asyncio.create_task(reaper())
    yield
    task.cancel()
    await asyncio.gather(task,return_exceptions=True)
    for sid in list(sessions):
        await close_session(sid)
    for job in jobs.values():
        if job.get('task'):
            job['task'].cancel()

app=FastAPI(title='Anuvad AI control API',version='1.0.0',lifespan=lifespan)

async def user(credentials: HTTPAuthorizationCredentials | None=Depends(security)) -> str:
    if credentials is None or credentials.scheme.lower()!='bearer':
        raise HTTPException(401,'Sign in with Google to continue.')
    if not os.getenv('FIREBASE_PROJECT_ID') or not os.getenv('GOOGLE_APPLICATION_CREDENTIALS'):
        raise HTTPException(503,'Firebase server verification is not configured.')
    try:
        def verify():
            if not firebase_admin._apps:
                firebase_admin.initialize_app(options={'projectId':os.environ['FIREBASE_PROJECT_ID']})
            return firebase_auth.verify_id_token(credentials.credentials,check_revoked=True)
        decoded=await asyncio.to_thread(verify)
        # Live sessions require a real Google-authenticated Firebase identity.
        if decoded.get('firebase',{}).get('sign_in_provider')!='google.com':
            raise ValueError('Google sign-in required')
        return decoded['uid']
    except Exception:
        raise HTTPException(401,'Invalid or expired Google sign-in. Please sign in again.') from None

def rate_limit(uid: str):
    now=time.monotonic()
    queue=requests[uid]
    while queue and queue[0]<now-60:
        queue.popleft()
    if len(queue)>=6:
        raise HTTPException(429,'Too many session or evaluation requests. Try again in a minute.')
    queue.append(now)

class SessionRequest(BaseModel):
    language: str=Field(pattern=r'^(mr-IN|hi-IN|en-IN)$')
    subject: str=Field(pattern=r'^(Auto|Maths|Physics|Chemistry|Computer Science)$')
    topic: str=Field(default='',max_length=200)
    voicelock: VoiceProfile | None=None
    level: str=Field(default='secondary',pattern=r'^(school|secondary|university)$')

def room_token(sid: str, room: str, tutor=False) -> str:
    return api.AccessToken(os.environ['LIVEKIT_API_KEY'],os.environ['LIVEKIT_API_SECRET']).with_identity(
        f'tutor-{sid}' if tutor else f'student-{sid}').with_ttl(timedelta(minutes=15)).with_grants(
        api.VideoGrants(room_join=True,room=room,can_publish=True,can_subscribe=True,can_publish_data=True,
                        can_publish_sources=['microphone'])).to_jwt()

@app.get('/health')
async def health():
    from voicelock import available
    missing=missing_config()
    provider=active_voice_provider()
    models={'live':os.getenv('GEMINI_LIVE_MODEL','gemini-3.1-flash-live-preview')} if provider=='gemini_live' else {'stt':'saaras:v4','llm':'sarvam-105b','tts':'bulbul:v4-flash'}
    return {'service':'Anuvad AI','status':'ok','ready':not missing,'missing':missing,'version':'1.1.0','voice_provider':provider,'voicelock_available':available(),'models':models}

@app.post('/v1/sessions')
async def create_session(body: SessionRequest, request: Request, uid: str=Depends(user)):
    if missing_config():
        raise HTTPException(503,'Voice backend needs provider, LiveKit and Firebase server configuration.')
    provider=active_voice_provider()
    if provider=='gemini_live':
        from gemini_engine import GeminiVoiceEngine as EngineCls
    else:
        from engine import VoiceEngine as EngineCls
    async with lock:
        rate_limit(uid)
        if any(s['uid']==uid for s in sessions.values()):
            raise HTTPException(429,'End your existing classroom before starting another.')
        if len(sessions)>=int(os.getenv('MAX_CONCURRENT_SESSIONS','8')):
            raise HTTPException(429,'Classrooms are busy. Try again shortly.')
        sid=uuid.uuid4().hex
        room=f'anuvad-{sid}'
        engine=EngineCls(sid,body.language,body.subject,body.topic,body.voicelock,body.level)
        sessions[sid]={'uid':uid,'engine':engine,'room':room,'deadline':time.monotonic()+min(900,int(os.getenv('MAX_SESSION_SECONDS','900')))}
    try:
        async with asyncio.timeout(25):
            await engine.start(os.environ['LIVEKIT_URL'],room_token(sid,room,True))
            if await request.is_disconnected():
                await close_session(sid)
                raise HTTPException(499,'Session creation cancelled by the client.')
    except asyncio.CancelledError:
        await close_session(sid)
        raise
    except Exception:
        await close_session(sid)
        raise HTTPException(502,'The voice engine could not connect. Check LiveKit, Sarvam models, credentials and provider quota.') from None
    return {'session_id':sid,'room_name':room,'livekit_url':os.environ['LIVEKIT_URL'],'participant_token':room_token(sid,room),'expires_at':int(time.time())+900}

enrollment_slots=asyncio.Semaphore(2)
@app.websocket('/v1/voicelock/enroll')
async def enroll_voice(ws: WebSocket):
    """Authenticated continuous calibration stream. PCM stays in RAM, <=10 s.
    No external provider receives this recording or either speaker embedding.
    """
    import numpy as np
    from voicelock import available,enroll
    await ws.accept()
    audio=bytearray()
    try:
        token=ws.headers.get('authorization','')
        if not token.startswith('Bearer '):raise ValueError('Google sign-in required.')
        uid=await user(HTTPAuthorizationCredentials(scheme='Bearer',credentials=token[7:]))
        rate_limit(uid)
        if not available():raise ValueError('VoiceLock models are not installed on this backend.')
        async with asyncio.timeout(22), enrollment_slots:
            consent=await ws.receive_json()
            if consent!={'consent':True,'adult_or_guardian':True,'format':'pcm16-16000-mono'}:
                raise ValueError('Explicit voice profile and adult/guardian consent required.')
            await ws.send_json({'state':'ready'})
            while True:
                msg=await ws.receive()
                if msg['type']=='websocket.disconnect':return
                if msg.get('bytes') is not None:
                    b=msg['bytes']
                    if len(b)>1280 or len(b)%2:raise ValueError('Invalid calibration audio frame.')
                    audio.extend(b)
                    if len(audio)>32000*10:raise ValueError('Calibration exceeds 10 seconds.')
                elif msg.get('text')=='finish':break
                else:raise ValueError('Invalid calibration message.')
            pcm=np.frombuffer(audio,dtype='<i2').astype(np.float32)/32768
            try:profile=await asyncio.to_thread(enroll,pcm)
            finally:pcm.fill(0)
            await ws.send_json({'state':'complete','profile':profile})
    except WebSocketDisconnect:pass
    except (ValueError,TimeoutError) as e:
        with contextlib.suppress(Exception):await ws.send_json({'state':'error','message':str(e) or 'Calibration timed out. Retry in a quiet room.'})
    except Exception:
        with contextlib.suppress(Exception):await ws.send_json({'state':'error','message':'Voice calibration failed. Check sign-in, backend models and connectivity.'})
    finally:
        audio[:]=bytes(len(audio));audio.clear()
        with contextlib.suppress(Exception):await ws.close()

def owned(sid,uid):
    record=sessions.get(sid)
    if record is None or record['uid']!=uid:
        raise HTTPException(404,'Session not found.')
    return record

@app.post('/v1/sessions/{sid}/end')
async def end_session(sid: str,uid: str=Depends(user)):
    if sid in sessions:
        owned(sid,uid)
        await close_session(sid)
    return {'status':'ended'}

@app.post('/v1/evaluations')
async def create_evaluation(uid: str=Depends(user)):
    from evaluate import validate_manifest,run_evaluation
    rate_limit(uid)
    if any(j['uid']==uid and j['status']=='running' for j in jobs.values()):
        raise HTTPException(429,'An evaluation is already running.')
    if sum(j['status']=='running' for j in jobs.values())>=2:
        raise HTTPException(429,'Evaluation capacity reached. Try again after an active run completes.')
    path=Path(os.getenv('EVALUATION_MANIFEST','../evaluation/corpus.json')).resolve()
    try:
        validate_manifest(path)
    except ValueError as e:
        raise HTTPException(409,str(e)) from None
    if missing_config():
        raise HTTPException(503,'Configure provider credentials before running the evaluation.')
    run=uuid.uuid4().hex
    job={'uid':uid,'run_id':run,'created':time.monotonic(),'status':'running','progress':0,'results':None}
    jobs[run]=job
    async def execute():
        try:
            job['results']=await run_evaluation(path,lambda p:job.update(progress=p))
            job['status']='complete'
        except Exception:
            job.update(status='failed',error='Provider evaluation failed; inspect server configuration and corpus. Failed rows remain in the results when available.')
    job['task']=asyncio.create_task(execute())
    return {'run_id':run,'status':'running'}

def owned_job(run,uid):
    job=jobs.get(run)
    if job is None or job['uid']!=uid:
        raise HTTPException(404,'Evaluation not found.')
    return job

@app.get('/v1/evaluations/{run}')
async def get_evaluation(run: str, uid: str=Depends(user)):
    job=owned_job(run,uid)
    return {k:v for k,v in job.items() if k not in {'task','uid','created'}}

@app.get('/v1/evaluations/{run}/report',response_class=PlainTextResponse)
async def evaluation_report(run: str, uid: str=Depends(user)):
    from evaluate import report
    return report(owned_job(run,uid))
