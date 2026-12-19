"""Regressions for question boundaries, CAS resource limits and speech integrity."""
import asyncio,json
from types import SimpleNamespace
from verifier import safe_parse_math,verify_question_math,verified_spoken_result
from engine import VoiceEngine
from stem import correct_technical_terms

def test_distinct_dykstra_projection_algorithm_is_preserved():
    question="Explain Dykstra's projection algorithm for convex sets"
    assert correct_technical_terms(question,'Computer Science')==(question,[])
    corrected,_=correct_technical_terms('dykstra shortest path with a priority queue','Computer Science')
    assert corrected.startswith('Dijkstra')

def test_cas_rejects_unbounded_and_undefined_inputs():
    for expression in ('factorial(100000000)','2**(2**12)','x**x','1/0','exp(exp(exp(100000)))'):
        assert safe_parse_math(expression) is None
    assert verify_question_math('integrate sin(x**12)') is None
    assert verify_question_math('solve x**12 = 2') is None

def test_verified_speech_uses_computed_result_in_each_language():
    result=verify_question_math('What is (123*17+19)/5?')
    assert result['numeric']==422
    for language in ('en-IN','mr-IN','hi-IN'):
        assert '422' in verified_spoken_result(result,language)

def test_simple_force_solver_does_not_ignore_additional_forces_or_invalid_mass():
    assert verify_question_math('Mass 2 kg, acceleration 3 m/s^2, applied force 10 N: calculate friction force') is None
    assert verify_question_math('Mass -2 kg, acceleration 3 m/s^2. Find force') is None
    assert verify_question_math('Mass four kilograms and acceleration three m/s². Find force')['numeric']==12
    assert verify_question_math('वस्तुमान ४ किलोग्राम आणि acceleration ३ m/s². बल किती?')['numeric']==12

def test_new_candidate_cannot_inherit_previous_identity_grace(monkeypatch):
    async def run():
        import engine as module
        e=VoiceEngine('regression','en-IN','Physics','')
        await e.source.aclose()
        e.verified_turn=True;e.verified_until=10**20
        e.stt_stream=SimpleNamespace(push_frame=lambda _:None)
        e.vad_stream=SimpleNamespace(push_frame=lambda _:None)
        class Filter:
            def push(self,_):return dict(pcm=bytes(640),accepted=False,transition='provisional',verification_ms=None)
        e.voice_filter=Filter()
        class Stream:
            def __init__(self,*a,**kw):pass
            def __aiter__(self):return self.frames()
            async def frames(self):yield SimpleNamespace(frame=SimpleNamespace(data=bytes(640)))
            async def aclose(self):pass
        monkeypatch.setattr(module.rtc,'AudioStream',Stream)
        await e.receive_audio(None)
        assert not e._voice_verified_now() and not e.verified_turn
    asyncio.run(run())


def test_obsolete_generation_error_does_not_poison_fresh_turn():
    async def run():
        e=VoiceEngine('stale-error','en-IN','Physics','')
        await e.source.aclose()
        async def fail_after_cancel():
            try:await asyncio.sleep(10)
            except asyncio.CancelledError:raise ConnectionError('provider cleanup failed')
        task=e.spawn(fail_after_cancel(),turn=0)
        await asyncio.sleep(0)
        e.gate.invalidate();task.cancel()
        await asyncio.gather(task,return_exceptions=True);await asyncio.sleep(0)
        packets=[]
        while not e.events.empty():packets.append(json.loads(e.events.get_nowait()))
        assert not any(p['type']=='error' for p in packets)
    asyncio.run(run())


def test_echo_gating_preserves_input_audio_clock_and_output_uses_20ms(monkeypatch):
    async def run():
        import engine as module
        from livekit import rtc
        e=VoiceEngine('audio-clock','en-IN','Physics','')
        await e.source.aclose()
        fed=[];played=[]
        e.stt_stream=SimpleNamespace(push_frame=lambda f:fed.append(f))
        e.vad_stream=SimpleNamespace(push_frame=lambda f:None)
        e.echo_guard.process=lambda _:True
        class Stream:
            def __init__(self,*a,**kw):pass
            def __aiter__(self):return self.frames()
            async def frames(self):yield SimpleNamespace(frame=rtc.AudioFrame(bytes(640),16000,1,320))
            async def aclose(self):pass
        monkeypatch.setattr(module.rtc,'AudioStream',Stream)
        await e.receive_audio(None)
        assert fed[0].samples_per_channel==320 and len(bytes(fed[0].data))==640
        class Source:
            async def capture_frame(self,f):played.append(f)
        e.source=Source()
        await e.play_frame(rtc.AudioFrame(bytes(6400),16000,1,3200),0)
        assert len(played)==10 and all(f.samples_per_channel==320 for f in played)
    asyncio.run(run())


def test_tutor_replay_is_not_committed_as_an_unseen_student_question():
    async def run():
        e=VoiceEngine('echo-text','en-IN','Physics','')
        await e.source.aclose()
        e.phase='speaking';e.recent_tutor_text='Force and acceleration are directly proportional for a constant mass.'
        assert e.looks_like_playback('Force and acceleration are directly proportional')
        assert not e.looks_like_playback('What if the mass doubles?')
    asyncio.run(run())


def test_vad_replay_is_reversible_but_independent_speech_cancels():
    async def run():
        e=VoiceEngine('double-talk','en-IN','Physics','')
        await e.source.aclose()
        e.source=SimpleNamespace(clear_queue=lambda:None)
        e.phase='speaking'
        e.response=asyncio.create_task(asyncio.sleep(30))
        e.echo_guard.correlation=.84
        e.speech_start()
        assert e.gate.turn==0 and not e.response.cancelled()
        e.echo_guard.correlation=None
        e.speech_start()
        assert e.pending_barge and e.gate.turn==0
        e.echo_guard.correlation=.2
        e.speech_start(confirmed=True)
        await asyncio.gather(e.response,return_exceptions=True)
        assert e.response.cancelled() and e.gate.turn==1
    asyncio.run(run())


def test_echo_finals_cannot_create_student_turn_after_garbled_partial():
    async def run():
        from livekit.agents import stt
        e=VoiceEngine('echo-final','en-IN','Physics','')
        await e.source.aclose()
        e.phase='speaking';e.recent_tutor_text='Acceleration is the change of velocity over time.'
        e.echo_guard.correlation=.81
        accepted=[]
        async def accepted_turn(*a):accepted.append(a)
        e._process_student_turn=accepted_turn
        class Stream:
            def __aiter__(self):return self.events()
            async def events(self):
                yield SimpleNamespace(type=stt.SpeechEventType.INTERIM_TRANSCRIPT,alternatives=[SimpleNamespace(text='change velocity')])
                e.echo_guard.correlation=.2
                yield SimpleNamespace(type=stt.SpeechEventType.FINAL_TRANSCRIPT,alternatives=[SimpleNamespace(text='different garbled ending')])
        e.stt_stream=Stream()
        await e.recognize()
        assert accepted==[] and e.echo_segment
    asyncio.run(run())


def test_verified_student_evidence_preserves_repeated_stem_terms():
    async def run():
        e=VoiceEngine('target-evidence','en-IN','Physics','')
        await e.source.aclose()
        e.voice_filter=object();e.verified_turn=True
        e.last_voice_decision={'accepted':True,'similarity':.82,'threshold':.50}
        e.phase='speaking';e.echo_guard.correlation=.70
        e.recent_tutor_text='Momentum is mass times velocity.'
        assert not e.probable_playback_echo()
        assert not e.looks_like_playback('Momentum is mass times velocity')
        e.verified_turn=False;e.verified_until=0
        assert e.probable_playback_echo()
    asyncio.run(run())


def test_local_continuation_requires_matching_candidate_and_target_identity():
    async def run():
        e=VoiceEngine('local-probe','en-IN','Physics','');await e.source.aclose()
        e.source=SimpleNamespace(clear_queue=lambda:None)
        e.phase='speaking';e.response=asyncio.create_task(asyncio.sleep(30))
        async def candidate(n):await e.handle_control({'type':'barge_candidate','payload':{'candidate_id':n}})
        async def confirm(n):await e.handle_control({'type':'barge_confirmed','payload':{'candidate_id':n,'after_local_mute':True}})
        await candidate(1);await confirm(0)
        assert e.gate.turn==0
        e.current_echo=True;await confirm(1)
        assert e.gate.turn==0
        e.current_echo=False;e.voice_filter=object()
        await candidate(2);await confirm(2)
        assert e.gate.turn==0  # A background speaker cannot use this faster path.
        e.verified_turn=True;e.last_voice_decision={'accepted':True}
        await candidate(3);await confirm(3)
        await asyncio.gather(e.response,return_exceptions=True)
        assert e.response.cancelled() and e.gate.turn==1 and e.client_candidate is None
        for t in list(e.tasks):t.cancel()
        await asyncio.gather(*e.tasks,return_exceptions=True)
    asyncio.run(run())
