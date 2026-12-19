import asyncio
import json
from pathlib import Path
import numpy as np
import pytest
from fastapi.testclient import TestClient
import server
from protocol import TurnGate,control,keyterms,percentile
from evaluate import mix_noise, recalled, validate_manifest

@pytest.fixture
def client(monkeypatch):
    for key in [*server.required, 'GEMINI_API_KEY', 'GOOGLE_API_KEY', 'VOICE_PROVIDER']:
        monkeypatch.delenv(key,raising=False)
    server.sessions.clear();server.requests.clear();server.jobs.clear()
    with TestClient(server.app) as client:
        yield client
    server.app.dependency_overrides.clear()

def test_health_does_not_claim_voice_ready(client):
    result=client.get('/health')
    assert result.status_code==200 and result.json()['ready'] is False
    assert 'SARVAM_API_KEY' in result.json()['missing']

def test_auth_required_and_invalid_config_does_not_authenticate(client):
    assert client.post('/v1/sessions',json={'language':'mr-IN','subject':'Physics'}).status_code==401
    assert client.post('/v1/sessions',headers={'Authorization':'Bearer fake'},json={'language':'mr-IN','subject':'Physics'}).status_code==503

def test_authenticated_setup_error_is_explicit(client):
    server.app.dependency_overrides[server.user]=lambda:'test-owner'
    assert client.post('/v1/sessions',json={'language':'mr-IN','subject':'Physics'}).status_code==503

def test_session_and_evaluation_ownership(client):
    server.app.dependency_overrides[server.user]=lambda:'intruder'
    server.sessions['private']={'uid':'owner'}
    server.jobs['private']={'uid':'owner','created':0}
    assert client.post('/v1/sessions/private/end').status_code==404
    assert client.get('/v1/evaluations/private').status_code==404
    server.sessions.clear()

def test_no_evaluation_without_consented_audio(client,monkeypatch):
    server.app.dependency_overrides[server.user]=lambda:'owner'
    monkeypatch.setenv('EVALUATION_MANIFEST',str(Path(__file__).parents[1]/'evaluation/corpus.json'))
    result=client.post('/v1/evaluations',json={})
    assert result.status_code==409 and 'NOT RUN' in result.json()['detail']

def test_unsupported_language_and_long_topic_are_rejected(client):
    server.app.dependency_overrides[server.user]=lambda:'owner'
    assert client.post('/v1/sessions',json={'language':'bad','subject':'Physics'}).status_code==422
    assert client.post('/v1/sessions',json={'language':'hi-IN','subject':'Physics','topic':'x'*201}).status_code==422

def test_turn_fence_rejects_late_completion():
    gate=TurnGate();old=gate.invalidate();gate.invalidate()
    assert not gate.valid(old)
    a=json.loads(gate.event('s','interrupt',{}));b=json.loads(gate.event('s','state',{}))
    assert a['turn_id']==2 and b['sequence']>a['sequence']

def test_protocol_validation():
    valid=json.dumps({'schema_version':1,'session_id':'s','sequence':1,'type':'sync','payload':{}}).encode()
    assert control(valid,'s') and not control(valid,'other')
    assert control(b'x'*16000,'s') is None
    assert control(b'[]','s') is None
    assert control(b'bad','s') is None

def test_percentiles_and_empty_measurements():
    assert percentile([], .5) is None
    assert percentile(list(range(1,21)),.5)==10
    assert percentile(list(range(1,21)),.95)==19

def test_noise_is_reproducible_and_exactly_ten_db():
    signal=np.sin(np.arange(16000)*.12)*.3
    noise=np.random.default_rng(5).normal(0,.1,8000)
    a,m=mix_noise(signal,noise,10,42);b,_=mix_noise(signal,noise,10,42)
    assert np.array_equal(a,b)
    assert m['snr_db_measured']==pytest.approx(10,abs=1e-9)
    assert np.max(np.abs(a))<=1

def test_silence_cannot_produce_fake_snr():
    with pytest.raises(ValueError):mix_noise(np.zeros(30),np.ones(30))

def test_term_recall_matches_words_not_substrings():
    assert recalled('Use Dijkstra and Big–O.',['Dijkstra','Big-O','graph'])==['Dijkstra','Big-O']
    assert recalled('forcefield',['force'])==[]

def test_keyterm_limit_and_unique_terms():
    hints=keyterms('Computer Science',','.join(f'term{i}' for i in range(70)))
    assert len(hints)==50 and len(set(hints))==50 and 'Dijkstra' in hints

def test_rate_limit(client):
    for _ in range(6):server.rate_limit('u')
    with pytest.raises(server.HTTPException) as exc:server.rate_limit('u')
    assert exc.value.status_code==429

def test_expired_auth_is_rejected(client,monkeypatch,tmp_path):
    monkeypatch.setenv('FIREBASE_PROJECT_ID','unit-fixture')
    monkeypatch.setenv('GOOGLE_APPLICATION_CREDENTIALS',str(tmp_path/'not-real.json'))
    monkeypatch.setattr(server.firebase_admin,'initialize_app',lambda **kw:None)
    def expired(*args,**kw):raise ValueError('synthetic expired token')
    monkeypatch.setattr(server.firebase_auth,'verify_id_token',expired)
    result=client.post('/v1/sessions',headers={'Authorization':'Bearer unit-fixture'},json={'language':'hi-IN','subject':'Maths'})
    assert result.status_code==401 and 'expired' in result.json()['detail']

def test_failed_room_creation_releases_engine_and_reservation(client,monkeypatch,tmp_path):
    import engine
    server.app.dependency_overrides[server.user]=lambda:'owner'
    for key in server.required:monkeypatch.setenv(key,'unit-fixture-'+('x'*32))
    credential=tmp_path/'unit.json';credential.write_text('{}')
    monkeypatch.setenv('GOOGLE_APPLICATION_CREDENTIALS',str(credential))
    monkeypatch.setenv('LIVEKIT_URL','wss://unit.invalid')
    closed=[]
    class Failing:
        def __init__(self,*args):pass
        async def start(self,*args):raise RuntimeError('synthetic provider 429')
        async def close(self):closed.append(True)
    class RoomAPI:
        def __init__(self):self.room=self
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def delete_room(self,*args):pass
    monkeypatch.setattr(engine,'VoiceEngine',Failing)
    monkeypatch.setattr(server.api,'LiveKitAPI',RoomAPI)
    result=client.post('/v1/sessions',json={'language':'mr-IN','subject':'Physics'})
    assert result.status_code==502 and closed==[True] and not server.sessions
