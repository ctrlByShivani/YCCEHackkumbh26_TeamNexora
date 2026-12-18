"""Synthetic transport tests; never included as real voice benchmark results."""
import asyncio
import contextlib
import json
from types import SimpleNamespace
import pytest
from engine import VoiceEngine

class Source:
    def __init__(self):self.frames=[];self.cleared=0
    def clear_queue(self):self.frames.clear();self.cleared+=1
    async def capture_frame(self,frame):self.frames.append(frame)
    async def wait_for_playout(self):pass

class Speech:
    def __init__(self):self.queue=asyncio.Queue()
    async def __aenter__(self):return self
    async def __aexit__(self,*args):pass
    def push_text(self,text):self.queue.put_nowait(SimpleNamespace(frame=text))
    def end_input(self):self.queue.put_nowait(None)
    def flush(self):pass
    def __aiter__(self):return self
    async def __anext__(self):
        value=await self.queue.get()
        if value is None:raise StopAsyncIteration
        return value

class Response:
    def __init__(self,block=False):self.block=block
    async def __aenter__(self):return self
    async def __aexit__(self,*args):pass
    def __aiter__(self):return self.tokens()
    async def tokens(self):
        yield SimpleNamespace(delta=SimpleNamespace(content='A concise answer.'))
        if self.block:await asyncio.sleep(30)

def test_streaming_response_does_not_wait_for_complete_llm():
    async def run():
        engine=VoiceEngine('unit','mr-IN','Physics','')
        await engine.source.aclose()
        engine.source=Source()
        engine.tts=SimpleNamespace(stream=lambda:Speech())
        engine.llm=SimpleNamespace(chat=lambda **kw:Response(block=True))
        task=asyncio.create_task(engine.answer(0,None))
        for _ in range(20):
            await asyncio.sleep(.005)
            if engine.source.frames:break
        assert engine.source.frames==['A concise answer.'] and not task.done()
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):await task
    asyncio.run(run())

def test_interruption_cancels_generation_and_no_late_queue_writes():
    async def run():
        engine=VoiceEngine('unit','hi-IN','Maths','')
        await engine.source.aclose()
        engine.source=Source()
        engine.tts=SimpleNamespace(stream=lambda:Speech())
        engine.llm=SimpleNamespace(chat=lambda **kw:Response(block=True))
        engine.response=asyncio.create_task(engine.answer(0,None))
        await asyncio.sleep(.02)
        engine.speech_start(confirmed=True)
        with contextlib.suppress(asyncio.CancelledError):await engine.response
        engine.emit('visual',{'kind':'formula'},turn=0)
        await asyncio.sleep(.02)
        assert engine.source.frames==[] and engine.source.cleared==1
        assert engine.gate.turn==1
        packets=[]
        while not engine.events.empty():packets.append(json.loads(engine.events.get_nowait()))
        assert not any(e['type']=='visual' for e in packets)
        assert any(e['type']=='interrupt' for e in packets)
    asyncio.run(run())

def test_provider_errors_propagate_instead_of_dummy_audio():
    async def run():
        engine=VoiceEngine('unit','mr-IN','Physics','')
        await engine.source.aclose()
        engine.source=Source()
        engine.tts=SimpleNamespace(stream=lambda:Speech())
        def fail(**kw):raise RuntimeError('synthetic 429')
        engine.llm=SimpleNamespace(chat=fail)
        with pytest.raises(ExceptionGroup):await engine.answer(0,None)
        assert engine.source.frames==[]
    asyncio.run(run())

def test_reconnect_sync_restores_current_turn_and_glossary():
    async def run():
        engine=VoiceEngine('unit','mr-IN','Physics','acceleration')
        await engine.source.aclose()
        engine.gate.turn=9
        await engine.handle_control({'type':'sync'})
        packets=[]
        while not engine.events.empty():packets.append(json.loads(engine.events.get_nowait()))
        assert all(e['turn_id']==9 for e in packets)
        assert packets[0]['payload']['state']=='listening'
        assert 'Kirchhoff' in packets[1]['payload']['terms']
    asyncio.run(run())

def test_dynamic_keyterms_go_to_recognizer_without_rewriting_text():
    async def run():
        engine=VoiceEngine('unit','hi-IN','Computer Science','')
        await engine.source.aclose()
        updated=[]
        engine.stt=SimpleNamespace(update_options=lambda **kw:updated.append(kw))
        await engine.handle_control({'type':'keyterms','payload':{'topic':'Dijkstra, priority queue'}})
        assert 'priority queue' in updated[0]['keyterms']
        assert len(updated[0]['keyterms'])<=50
    asyncio.run(run())

def test_real_silero_runtime_accepts_pcm_silence_fixture():
    import numpy as np
    from evaluate import count_silero_triggers
    # Actual ONNX inference validates stream setup; synthetic silence is not a
    # classroom noise benchmark and is never added to evaluation results.
    assert asyncio.run(count_silero_triggers(np.zeros(16000,dtype=np.float32)))==0

def test_rtc_input_stream_closes_on_track_end(monkeypatch):
    import engine as module
    async def run():
        engine=VoiceEngine('unit','mr-IN','Physics','')
        await engine.source.aclose()
        fed=[];closed=[]
        engine.stt_stream=SimpleNamespace(push_frame=lambda f:fed.append(('stt',f)))
        engine.vad_stream=SimpleNamespace(push_frame=lambda f:fed.append(('vad',f)))
        class Stream:
            def __init__(self,*args,**kw):pass
            def __aiter__(self):return self.frames()
            async def frames(self):yield SimpleNamespace(frame='pcm-fixture')
            async def aclose(self):closed.append(True)
        monkeypatch.setattr(module.rtc,'AudioStream',Stream)
        engine.input_track='unit'
        await engine.receive_audio(None)
        assert fed==[('stt','pcm-fixture'),('vad','pcm-fixture')]
        assert closed==[True] and engine.input_track is None
    asyncio.run(run())

def test_required_sarvam_configuration_uses_supported_tts_buffer():
    import aiohttp
    from livekit.plugins import sarvam
    async def run():
        async with aiohttp.ClientSession() as session:
            model=sarvam.TTS(api_key='unit-test-not-a-real-key',model='bulbul:v4-flash',speaker='shubh_enhi_ads',target_language_code='mr-IN',speech_sample_rate=16000,output_audio_codec='linear16',min_buffer_size=30,max_chunk_length=100,http_session=session)
            assert model.sample_rate==16000
            await model.aclose()
    asyncio.run(run())

def test_learning_language_is_explicit_for_english_and_devanagari():
    async def run():
        for code,expected in [('en-IN','English (Indian English)'),('hi-IN','Hindi, written in Devanagari'),('mr-IN','Marathi, written in Devanagari')]:
            engine=VoiceEngine('unit',code,'Physics','')
            await engine.source.aclose()
            assert expected in engine.chat.items[0].text_content
    asyncio.run(run())

def test_short_answer_schedules_visual_without_blocking_speech(monkeypatch):
    async def run():
        engine=VoiceEngine('unit','en-IN','Auto','')
        await engine.source.aclose()
        engine.source=Source()
        engine.tts=SimpleNamespace(stream=lambda:Speech())
        engine.llm=SimpleNamespace(chat=lambda **kw:Response())
        seen=[]
        async def slow_visual(text,turn,segment,audio_started):
            seen.append(text)
            await asyncio.sleep(30)
        monkeypatch.setattr(engine,'visual',slow_visual)
        await asyncio.wait_for(engine.answer(0,None),.5)
        await asyncio.sleep(0)
        assert seen==['A concise answer.']
        assert engine.source.frames==['A concise answer.']
        for task in list(engine.tasks):task.cancel()
        await asyncio.gather(*engine.tasks,return_exceptions=True)
    asyncio.run(run())


def test_student_turn_injects_sympy_and_rag_without_polluting_chat(monkeypatch):
    async def run():
        engine = VoiceEngine('unit', 'en-IN', 'Physics', '')
        await engine.source.aclose()
        captured = []

        async def fake_answer(turn, speech_end, evidence_text=''):
            captured.append(evidence_text)

        monkeypatch.setattr(engine, 'answer', fake_answer)
        await engine._process_student_turn('What is the force for mass 2 kg and acceleration 3 m/s^2?', 1.0, False)
        await asyncio.sleep(0.02)

        assert captured and '6 N' in captured[0] and 'Newton' in captured[0]
        assert len(engine.chat.items) == 3  # 2 system + 1 user; evidence is transient per-turn
        packets = []
        while not engine.events.empty():
            packets.append(json.loads(engine.events.get_nowait()))
        tx = [p for p in packets if p['type'] == 'transcript']
        assert tx and tx[0]['payload']['raw_text'].startswith('What is the force')

    asyncio.run(run())


def test_visual_rejects_broken_python_and_parses_fenced_json():
    async def run():
        engine = VoiceEngine('unit', 'en-IN', 'Computer Science', 'recursion')
        await engine.source.aclose()
        engine.latest_question = 'Show binary search'
        engine.latest_rag_sources = ['Binary Search (CLRS)']

        class VisualResp:
            def __init__(self, payload):
                self.payload = payload

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

            def __aiter__(self):
                return self.tokens()

            async def tokens(self):
                yield SimpleNamespace(delta=SimpleNamespace(content=self.payload))

        started = asyncio.Event()
        started.set()

        # Broken Python code must be rejected by AST syntax verifier
        bad_json = '```json\n{"subject":"Computer Science","topic":"Binary search","kind":"code","title":"Buggy","content":"def f(:\\n  pass"}\n```'
        engine.llm = SimpleNamespace(chat=lambda **kw: VisualResp(bad_json))
        await engine.visual('Explanation', 0, 'seg-1', started)
        pkts = []
        while not engine.events.empty():
            pkts.append(json.loads(engine.events.get_nowait()))
        assert not any(p['type'] == 'visual' for p in pkts)

        # Valid Python code is accepted and includes RAG ref
        good_json = '```json\n{"subject":"Computer Science","topic":"Binary search","kind":"code","title":"Valid","content":"def search(a):\\n    return len(a)"}\n```'
        engine.llm = SimpleNamespace(chat=lambda **kw: VisualResp(good_json))
        await engine.visual('Explanation', 0, 'seg-2', started)
        pkts2 = []
        while not engine.events.empty():
            pkts2.append(json.loads(engine.events.get_nowait()))
        vis = [p for p in pkts2 if p['type'] == 'visual']
        assert len(vis) == 1 and 'Ref: Binary Search (CLRS)' in vis[0]['payload']['content']

    asyncio.run(run())
