"""Offline tests for the provider chain, the local STT adapter and the TTS fallbacks.
No network, no model download: the heavy parts are stubbed."""
from __future__ import annotations

import asyncio

import numpy as np
import pytest

from ed02 import config as cfg
from ed02.local_stt import WhisperSTT
from ed02.tts_fallback import EdgeTTSStream


# ----------------------------------------------------------------------------- config / chain
def test_llm_chain_order_and_pinning(monkeypatch):
    s = cfg.Settings(api_key='k1', groq_api_key='k2', gemini_api_key='k3', local_llm_url='http://127.0.0.1:1234/v1')
    assert [e.name for e in s.llm_endpoints()] == ['sarvam', 'groq', 'gemini', 'local']
    s.llm_provider = 'groq'
    assert s.llm_endpoints()[0].name == 'groq'
    s2 = cfg.Settings(api_key='', groq_api_key='k2', gemini_api_key='')
    assert [e.name for e in s2.llm_endpoints()] == ['groq']
    assert s2.stt_chain() == ['groq', 'whisper'] and s2.tts_choice() == 'edge'
    assert cfg.Settings(api_key='', groq_api_key='', gemini_api_key='').stt_chain() == ['whisper']
    assert cfg.Settings(api_key='k', groq_api_key='g', gemini_api_key='', stt_provider='groq').stt_chain() == ['groq', 'whisper']
    assert cfg.Settings(api_key='k', gemini_api_key='').stt_choice() == 'sarvam' and cfg.Settings(api_key='k', groq_api_key='g', gemini_api_key='').stt_chain() == ['sarvam', 'groq', 'whisper']
    assert cfg.Settings(api_key='', groq_api_key='g', gemini_api_key='x').stt_chain() == ['groq', 'gemini', 'whisper']
    assert cfg.Settings(api_key='k', tts_provider='browser').tts_choice() == 'browser'


def test_edge_voices_cover_every_session_language():
    assert set(cfg.LANGUAGES) <= set(cfg.EDGE_VOICES)
    assert set(cfg.LANGUAGES) <= set(cfg.WHISPER_LANG)


# ----------------------------------------------------------------------------- local STT
class FakeSegment:
    def __init__(self, text):
        self.text = text


class FakeModel:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, **kw):
        self.calls.append(kw)
        return iter([FakeSegment(f'heard {len(audio)} samples')]), None


def test_whisper_adapter_segments_in_order_and_keyterm_prompt():
    async def run():
        events = []
        stt = WhisperSTT(cfg.Settings(), 'mr-IN', ['Dijkstra', 'Big-O'], lambda k, d: events.append((k, d)))
        stt._model = FakeModel()
        stt.ready.set()
        seg1 = stt.start_segment(bytes(640))
        stt.push(bytes(16000))            # 0.5 s
        stt.end_segment()
        seg2 = stt.start_segment(b'')
        stt.push(bytes(32000))
        stt.end_segment()
        await asyncio.wait_for(seg2.done.wait(), 5)
        await asyncio.wait_for(seg1.done.wait(), 5)
        finals = [d for k, d in events if k == 'final']
        assert [f['segment'] for f in finals] == [seg1.id, seg2.id]
        assert finals[0]['text'].startswith('heard')
        kw = stt._model.calls[0]
        assert kw['language'] == 'mr' and 'Dijkstra' in kw['initial_prompt'] and 'Big-O' in kw['initial_prompt']
        stt.update_keyterms(['eigenvalue'])
        assert events[-1][0] == 'keyterms_ack' and events[-1][1]['count'] == 1
        await stt.close()
    asyncio.run(run())


def test_whisper_adapter_ignores_too_short_audio():
    async def run():
        events = []
        stt = WhisperSTT(cfg.Settings(), 'hi-IN', [], lambda k, d: events.append((k, d)))
        stt._model = FakeModel()
        seg = stt.start_segment(b'')
        stt.push(bytes(2000))             # 62 ms: not decoded
        stt.end_segment()
        await asyncio.wait_for(seg.done.wait(), 5)
        assert seg.text == '' and stt._model.calls == []
    asyncio.run(run())


# ----------------------------------------------------------------------------- Edge TTS stream
def test_edge_stream_orders_chunks_and_streams_pieces(monkeypatch):
    async def run():
        s = EdgeTTSStream(cfg.Settings(), 'hi-IN')

        async def fake_synth(idx, text):
            await asyncio.sleep(0.05 if idx == 0 else 0.0)     # second chunk finishes first
            s._push(idx, bytes(3200 * (idx + 1)), False)
            s._push(idx, bytes(500), True)
        monkeypatch.setattr(s, '_synth', fake_synth)
        await s.send('a')
        await s.send('b')
        s.end_input()
        got = [(i, len(p)) async for i, p in s.audio()]
        assert [i for i, _ in got] == sorted(i for i, _ in got)
        assert sum(n for i, n in got if i == 0) == 3700 and sum(n for i, n in got if i == 1) == 6900
        assert max(n for _, n in got) <= 3200
        assert s.first_audio_at is not None
    asyncio.run(run())


def test_edge_stream_raises_on_failure(monkeypatch):
    async def run():
        s = EdgeTTSStream(cfg.Settings(), 'ta-IN')

        async def fake_synth(idx, text):
            s._push(idx, RuntimeError('403'), True)
        monkeypatch.setattr(s, '_synth', fake_synth)
        await s.send('x')
        s.end_input()
        with pytest.raises(RuntimeError):
            async for _ in s.audio():
                pass
    asyncio.run(run())


def test_edge_voice_per_language():
    assert EdgeTTSStream(cfg.Settings(), 'mr-IN').voice.startswith('mr-IN')
    assert EdgeTTSStream(cfg.Settings(), 'xx-XX').voice.startswith('hi-IN')
    assert isinstance(np.zeros(1), np.ndarray)
