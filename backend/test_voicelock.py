"""Unit and synthetic integration tests for VoiceLock enrollment, SpeakerFilter, and two-stage barge-in."""
import asyncio
import json
from types import SimpleNamespace
import numpy as np
import pytest

import voicelock
from engine import VoiceEngine
from voicelock import SpeakerFilter, VoiceProfile, cosine, enroll


def _valid_profile(**overrides):
    emb = [0.0] * 256
    emb[0] = 1.0
    spk = [0.0] * 192
    spk[0] = 1.0
    base = dict(
        model='scicom-agent10m-int8-e5799ee4',
        embedding=emb,
        speaker_embedding=spk,
        threshold=0.45,
        calibration_min_similarity=0.72,
        mode='balanced',
        sensitivity=0.0,
        session_consent=True,
    )
    base.update(overrides)
    return VoiceProfile(**base)


def test_voice_profile_requires_consent_and_finite_vectors():
    with pytest.raises(Exception):
        _valid_profile(session_consent=False)
    with pytest.raises(Exception):
        _valid_profile(speaker_embedding=[0.0] * 192)
    with pytest.raises(Exception):
        _valid_profile(embedding=[float('nan')] + [0.0] * 255)
    p = _valid_profile()
    assert p.threshold == pytest.approx(0.45)


def test_explicit_interrupt_cancels_even_with_unconfirmed_voice_lock():
    async def run():
        engine=VoiceEngine('manual-test','en-IN','Physics','')
        await engine.source.aclose()
        cleared=[]
        engine.source=SimpleNamespace(clear_queue=lambda:cleared.append(True))
        engine.voice_filter=SimpleNamespace()
        engine.response=asyncio.create_task(asyncio.sleep(5))
        await engine.handle_control({'type':'interrupt','payload':{'manual':True}})
        await asyncio.gather(engine.response,return_exceptions=True)
        assert engine.response.cancelled() and cleared and engine.gate.turn==1
    asyncio.run(run())


def test_local_barge_candidate_is_reversible_and_does_not_cancel_unverified():
    async def run():
        engine=VoiceEngine('candidate-test','en-IN','Physics','')
        await engine.source.aclose()
        engine.voice_filter=SimpleNamespace()
        engine.response=asyncio.create_task(asyncio.sleep(5))
        await engine.handle_control({'type':'barge_candidate','payload':{}})
        assert not engine.response.cancelled() and engine.gate.turn==0 and engine.ducked
        await asyncio.sleep(1.05)
        assert not engine.ducked and not engine.response.cancelled()
        engine.response.cancel();await asyncio.gather(engine.response,return_exceptions=True)
    asyncio.run(run())


def test_enroll_rejects_short_silent_and_clipping_audio():
    with pytest.raises(ValueError, match='8 seconds'):
        enroll(np.zeros(16000 * 3, dtype=np.float32))
    with pytest.raises(ValueError, match='clean speech'):
        enroll(np.zeros(16000 * 8, dtype=np.float32))
    clipping = np.ones(16000 * 8, dtype=np.float32) * 0.995
    with pytest.raises(ValueError, match='clipping'):
        enroll(clipping)


def test_speaker_filter_accepts_primary_and_rejects_impostor_with_active_window(monkeypatch):
    primary_vec = np.zeros(192, dtype=np.float32)
    primary_vec[0] = 1.0
    impostor_vec = np.zeros(192, dtype=np.float32)
    impostor_vec[1] = 1.0

    class FakeStream:
        def __init__(self, *args, **kwargs):
            self.emb = np.zeros((1, 256), np.float32)
            self.g_since = 0

        def push(self, x):
            return x.copy()

        def close(self):
            pass

    monkeypatch.setattr(voicelock, 'OnnxStream', FakeStream)
    mode = {'speaker': 'primary'}

    def fake_embed(clip):
        # Verify active window never feeds leading all-zero silent frames.
        assert np.mean(np.abs(clip[:320])) > 1e-4
        return primary_vec if mode['speaker'] == 'primary' else impostor_vec

    monkeypatch.setattr(voicelock, 'speaker_embed', fake_embed)

    sf = SpeakerFilter(_valid_profile(threshold=0.45))
    silence = np.zeros(320, dtype='<i2').tobytes()
    for _ in range(10):
        out = sf.push(silence)
        assert out['accepted'] is False and out['candidate'] is False

    # Feed primary speaker speech (0.1 amplitude sine)
    t = np.arange(320, dtype=np.float32) / 16000.0
    speech = (np.sin(2 * np.pi * 220 * t) * 0.2 * 32767).astype('<i2').tobytes()

    transitions = []
    for _ in range(30):
        res = sf.push(speech)
        if res['transition']:
            transitions.append(res['transition'])
    assert 'provisional' in transitions
    assert 'accepted' in transitions
    assert sf.accepted == 1 and sf.rejected == 0
    assert res['snr_db'] is not None and res['snr_db'] > 10.0

    # Silence closes turn
    for _ in range(25):
        sf.push(silence)

    # Feed impostor speaker -> provisional then rejected!
    mode['speaker'] = 'impostor'
    imp_transitions = []
    for _ in range(30):
        res = sf.push(speech)
        if res['transition']:
            imp_transitions.append(res['transition'])
    assert 'provisional' in imp_transitions
    assert 'rejected' in imp_transitions
    assert sf.rejected >= 1
    sf.close()


def test_balanced_preserves_verified_primary_when_extractor_misses_quiet_speech(monkeypatch):
    class SuppressedExtractor:
        def __init__(self,*args,**kw):self.emb=np.zeros((1,256),np.float32);self.g_since=999
        def push(self,x):return np.zeros_like(x)
        def close(self):pass
    monkeypatch.setattr(voicelock,'OnnxStream',SuppressedExtractor)
    speaker=np.zeros(192,np.float32);speaker[0]=1
    monkeypatch.setattr(voicelock,'speaker_embed',lambda _:speaker)
    sf=SpeakerFilter(_valid_profile())
    for _ in range(10):sf.push(bytes(640))
    sf.raw_active=True
    x=(np.sin(np.arange(320)*.09)*2000).astype('<i2').tobytes()
    for _ in range(200):result=sf.push(x)
    assert result['accepted'] and np.max(np.abs(np.frombuffer(result['pcm'],dtype='<i2')))>100
    sf.close()


def test_second_utterance_respects_real_embedding_minimum_sample_length(monkeypatch):
    class Extractor:
        def __init__(self,*args,**kw):self.emb=np.zeros((1,256),np.float32);self.g_since=0
        def push(self,x):self.g_since=0 if np.any(x) else 999;return x.copy()
        def close(self):pass
    calls=[]
    def embed(x):
        calls.append(len(x))
        assert len(x)>=6400,'ECAPA needs at least 400ms, including on a recent-speaker fast path'
        speaker=np.zeros(192,np.float32);speaker[0]=1;return speaker
    monkeypatch.setattr(voicelock,'OnnxStream',Extractor)
    monkeypatch.setattr(voicelock,'speaker_embed',embed)
    sf=SpeakerFilter(_valid_profile())
    x=(np.sin(np.arange(320)*.12)*3000).astype('<i2').tobytes()
    for _ in range(10):sf.push(bytes(640))
    for _ in range(50):sf.push(x)
    for _ in range(30):sf.push(bytes(640))
    for _ in range(40):last=sf.push(x)
    assert sf.accepted>=2 and last['accepted'] and min(calls)>=6400
    sf.close()


def test_engine_two_stage_barge_in_ducks_then_resumes_on_reject(monkeypatch):
    async def run():
        decisions = [
            dict(pcm=b'\x00' * 640, accepted=False, candidate=True, provisional=True, transition='provisional', similarity=None, threshold=0.45, snr_db=12.0, retention_db=0.0, extraction_ms=1.0, verification_ms=None, accepted_events=0, rejected_events=0, recalibrate_recommended=False),
            dict(pcm=b'\x00' * 640, accepted=False, candidate=False, provisional=False, transition='rejected', similarity=0.12, threshold=0.45, snr_db=12.0, retention_db=-8.0, extraction_ms=1.0, verification_ms=4.0, accepted_events=0, rejected_events=1, recalibrate_recommended=False),
        ]

        class FakeFilter:
            def __init__(self, prof):
                self.provisional_active = False

            def push(self, pcm):
                d = decisions.pop(0)
                self.provisional_active = d['provisional']
                return d

            def close(self):
                pass

        import engine as eng_mod
        from livekit import rtc

        engine = eng_mod.VoiceEngine('vl-test', 'en-IN', 'Physics', '')
        await engine.source.aclose()
        engine.voice_filter = FakeFilter(None)
        engine.audio_worker = None
        engine.stt_stream = SimpleNamespace(push_frame=lambda f: None)
        engine.vad_stream = SimpleNamespace(push_frame=lambda f: None)

        # Simulate active AI response
        async def active_resp():
            await asyncio.sleep(5)

        engine.response = asyncio.create_task(active_resp())

        class FakeStream:
            def __init__(self, *args, **kwargs):
                pass

            def __aiter__(self):
                return self.frames()

            async def frames(self):
                for _ in range(2):
                    yield SimpleNamespace(frame=rtc.AudioFrame(b'\x01\x00' * 320, 16000, 1, 320))

            async def aclose(self):
                pass

        monkeypatch.setattr(eng_mod.rtc, 'AudioStream', FakeStream)
        await engine.receive_audio(None)

        # Active response was NOT cancelled because Stage 2 rejected!
        assert not engine.response.cancelled()
        assert engine.false_interruptions == 1
        assert engine.ducked is False

        pkts = []
        while not engine.events.empty():
            pkts.append(json.loads(engine.events.get_nowait()))
        actions = [p['payload']['action'] for p in pkts if p['type'] == 'playback']
        assert actions == ['duck', 'resume']
        assert any(p['type'] == 'voicelock' and p['payload']['state'] == 'filtered' for p in pkts)

        engine.response.cancel()
        await asyncio.gather(engine.response, return_exceptions=True)

    asyncio.run(run())
