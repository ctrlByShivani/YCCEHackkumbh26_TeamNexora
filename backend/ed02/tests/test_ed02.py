"""Offline tests for the ED-02 engine: no provider calls, no network.

Run from backend/:  .venv\\Scripts\\python.exe -m pytest ed02/tests -q
"""
from __future__ import annotations

import asyncio
import json
import math

import numpy as np
import pytest

from ed02.config import VADConfig
from ed02.textproc import Chunker, detect_language, speakable, term_hits
from ed02.vad import Endpointer, hangover_for


# ----------------------------------------------------------------------------- text
@pytest.mark.parametrize('text,lang', [
    ('Dijkstra algorithm graph-मध्ये shortest path कसा शोधतो?', 'mr-IN'),
    ('इस matrix का eigenvalue क्या बताता है?', 'hi-IN'),
    ('Kirchhoff चा नियम circuit मध्ये कसा वापरायचा?', 'mr-IN'),
    ('What is the time complexity of binary search?', 'en-IN'),
    ('Dijkstra algorithm எப்படி வேலை செய்கிறது?', 'ta-IN'),
    ('Eigenvalue అంటే ఏమిటి?', 'te-IN'),
])
def test_detect_language(text, lang):
    assert detect_language(text)['lang'] == lang


def test_code_mix_ratio():
    r = detect_language('इस algorithm की Big-O complexity समझाओ')
    assert 0.3 < r['code_mix'] < 0.7


def test_speakable_strips_markdown_and_latex():
    out = speakable('**Ohm** का नियम: `V = I R` और $\\frac{V}{R}$ # heading')
    assert '*' not in out and '`' not in out and '$' not in out and '#' not in out and '\\' not in out


def test_chunker_short_first_chunk_and_no_decimal_split():
    c = Chunker()
    out = []
    for tok in ['Acceleration 3.5', ' m/s² है, ', 'यानी velocity हर ', 'second 3.5 से बढ़ती है। ',
                'इसे Newton के दूसरे नियम से जोड़ सकते हैं। ']:
        out += c.push(tok)
    out += c.flush()
    assert out[0].endswith(',') and len(out[0]) < 40          # fast first clause
    assert all('3.' not in ch or '3.5' in ch for ch in out)   # never split 3.5
    assert ''.join(out).replace(' ', '') == speakable(''.join([
        'Acceleration 3.5', ' m/s² है, ', 'यानी velocity हर ', 'second 3.5 से बढ़ती है। ',
        'इसे Newton के दूसरे नियम से जोड़ सकते हैं। '])).replace(' ', '')


@pytest.mark.parametrize('text,term,hit', [
    ('इस algorithm की big o complexity', 'Big-O', True),
    ('Big-O notation', 'Big-O', True),
    ('eigen values निकालो', 'eigenvalue', False),   # split term is a miss for raw recall
    ('eigenvalues निकालो', 'eigenvalue', True),
    ('Kirchoff का नियम', 'Kirchhoff', False),      # mangled term is a miss, no fuzzy credit
    ('binary search tree', 'binary search', True),
])
def test_term_hits(text, term, hit):
    assert bool(term_hits(text, [term])) is hit


def test_hangover_adapts_to_partial():
    cfg = VADConfig()
    assert hangover_for('Dijkstra क्या है?', cfg) == cfg.hard_end_question_ms
    assert hangover_for('मुझे eigenvalue और', cfg) == cfg.hard_end_incomplete_ms
    assert hangover_for('binary search समझाओ', cfg) == cfg.hard_end_ms


# ----------------------------------------------------------------------------- VAD
class FakeModel:
    """Silero stand-in: speech probability = 1 when the window is loud, else 0
    (or a fixed babble probability to emulate classroom chatter)."""

    def __init__(self, babble_prob: float = 0.0):
        self.babble_prob = babble_prob

    def __call__(self, w):
        rms = float(np.sqrt(np.mean(w * w)))
        return 0.98 if rms > 0.05 else self.babble_prob


def frames(level: float, ms: int, seed: int = 0):
    rng = np.random.default_rng(seed)
    n = int(16000 * ms / 1000)
    x = rng.normal(0, level, n).astype(np.float32)
    pcm = (np.clip(x, -1, 1) * 32767).astype('<i2').tobytes()
    return [pcm[i:i + 640] for i in range(0, len(pcm), 640)]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def run(ep: Endpointer, clock: Clock, chunks, ref=0.0):
    out = []
    for f in chunks:
        clock.t += 0.02
        out += ep.feed(f, ref)
    return out


def test_endpointer_lifecycle_and_timing():
    clock = Clock()
    ep = Endpointer(VADConfig(), model=FakeModel(), clock=clock)
    run(ep, clock, frames(0.003, 1000))                        # quiet room: background learned
    ev = run(ep, clock, frames(0.12, 800, 1))
    assert [e.kind for e in ev] == ['start']
    ev = run(ep, clock, frames(0.003, 300, 2))
    assert [e.kind for e in ev] == ['soft_end']
    ev = run(ep, clock, frames(0.12, 300, 3))
    assert [e.kind for e in ev] == ['resume']
    ev = run(ep, clock, frames(0.003, 900, 4))
    kinds = [e.kind for e in ev]
    assert kinds == ['soft_end', 'hard_end']
    soft, hard = ev
    assert 180 <= (hard.t - soft.t) * 1000 + 200 <= 560        # ~450 ms hang-over after last speech


def test_babble_at_10db_below_does_not_trigger():
    """Babble that Silero calls 'speech' must not start a turn: level gate vs background median."""
    clock = Clock()
    ep = Endpointer(VADConfig(), model=FakeModel(babble_prob=0.9), clock=clock)
    ev = run(ep, clock, frames(0.0316, 6000))                 # -30 dBFS babble, prob 0.9 throughout
    assert not [e for e in ev if e.kind == 'start']
    ev = run(ep, clock, frames(0.1, 600, 7))                   # learner at -20 dBFS (10 dB SNR)
    assert [e.kind for e in ev][:1] == ['start']


def test_echo_double_talk_gate():
    """While the tutor is audible, echo at the learned level is gated; louder learner speech passes."""
    clock = Clock()
    ep = Endpointer(VADConfig(), model=FakeModel(), clock=clock)
    run(ep, clock, frames(0.003, 1000))
    ep.tutor_audible = True
    ev = run(ep, clock, frames(0.06, 3000, 5), ref=0.2)       # echo: loud enough for 'speech', ratio 0.3
    assert not [e for e in ev if e.kind == 'start']
    assert ep.echo_gain is not None and 0.2 < ep.echo_gain < 0.45
    ev = run(ep, clock, frames(0.25, 400, 6), ref=0.2)        # learner barges in clearly louder
    assert [e.kind for e in ev][:1] == ['start']


# ----------------------------------------------------------------------------- session logic
class FakeWS:
    def __init__(self):
        self.text: list[dict] = []
        self.audio: list[tuple[int, int]] = []

    async def send_text(self, t):
        self.text.append(json.loads(t))

    async def send_bytes(self, b):
        import struct
        turn, chunk, _ = struct.unpack_from('<IHH', b)
        self.audio.append((turn, len(b) - 8))

    def kinds(self, kind):
        return [m for m in self.text if m['type'] == kind]


class FakeSTT:
    def __init__(self):
        from ed02.providers import Segment
        self.Segment = Segment
        self.open = None
        self.n = 0
        self.closed_segments = []

    def start_segment(self, preroll):
        self.n += 1
        self.open = self.Segment(self.n, 0.0)
        return self.open

    def push(self, pcm):
        pass

    def end_segment(self):
        seg, self.open = self.open, None
        self.closed_segments.append(seg)
        return seg

    def update_keyterms(self, terms):
        self.terms = terms


class FakeSock:
    def __init__(self):
        self.sent, self.done = [], False
        self.q: asyncio.Queue = asyncio.Queue()

    async def send(self, text):
        self.sent.append(text)
        for _ in range(8):                                  # 8 x 100 ms of audio per chunk
            await self.q.put((len(self.sent) - 1, b'\x01\x00' * 1600))

    def end_input(self):
        self.q.put_nowait(None)

    async def audio(self):
        while True:
            item = await self.q.get()
            if item is None:
                return
            await asyncio.sleep(0.02)                       # ~5x real time, like the provider
            yield item

    async def close(self):
        pass


class FakePool:
    async def get(self, lang):
        return FakeSock(), True


class FakeLLM:
    def __init__(self, text='Dijkstra हर step पर सबसे छोटी distance वाला node चुनता है। इसलिए priority queue लगती है।'):
        self.text = text

    async def stream(self, messages, info, **kw):
        info['model'] = 'fake'
        for i in range(0, len(self.text), 6):
            await asyncio.sleep(0.002)
            yield self.text[i:i + 6]

    async def complete(self, messages, model, max_tokens=300):
        return '{"kind":"steps","title":"Dijkstra","lines":["1. dist[src]=0","2. pop min node"]}'


def make_session():
    from ed02.config import SETTINGS
    from ed02.session import Session
    s = Session(FakeWS(), None, SETTINGS, lambda rec: None)
    s.stt, s.tts, s.llm = FakeSTT(), FakePool(), FakeLLM()
    s.client_name = 'test'
    return s


def ev(kind, t, ms=500.0):
    from ed02.vad import VADEvent
    return VADEvent(kind, t, ms)


def finalise(s, text):
    seg = s.stt.closed_segments[-1]
    seg.text = text
    seg.final_at = 0.0
    seg.done.set()
    s.on_stt('final', {'segment': seg.id, 'text': text})


async def settle(t=0.15):
    await asyncio.sleep(t)


def test_preemptive_generation_holds_audio_until_speech_end():
    async def go():
        s = make_session()
        s.on_start(ev('start', 1.0))
        s.on_soft_end(ev('soft_end', 2.0))
        finalise(s, 'Dijkstra algorithm में priority queue क्यों use करते हैं?')
        await settle()
        assert s.gen is not None and s.gen.preemptive
        assert s.ws.audio == [] and not s.ws.kinds('tutor_chunk')    # nothing leaves before speech_end
        s.on_hard_end(ev('hard_end', 2.25))
        await settle(0.3)
        assert s.ws.audio and all(t == s.gen.id for t, _ in s.ws.audio)
        assert s.ws.kinds('turn_metrics')[0]['preemptive'] is True
    asyncio.run(go())


def test_resume_discards_preemptive_answer_silently():
    async def go():
        s = make_session()
        s.on_start(ev('start', 1.0))
        s.on_soft_end(ev('soft_end', 2.0))
        finalise(s, 'acceleration और velocity का फर्क')
        await settle()
        first = s.gen
        s.on_resume(ev('resume', 2.2))
        assert first.cancelled and s.ws.audio == []
        s.on_soft_end(ev('soft_end', 3.0))
        finalise(s, 'उदाहरण से बताओ')
        s.on_hard_end(ev('hard_end', 3.25))
        await settle(0.3)
        assert s.gen is not first
        assert s.gen.question.startswith('acceleration और velocity का फर्क') and 'उदाहरण' in s.gen.question
        assert {t for t, _ in s.ws.audio} == {s.gen.id}
    asyncio.run(go())


def test_barge_in_pause_then_cut_fences_old_turn():
    async def go():
        s = make_session()
        s.on_start(ev('start', 1.0))
        s.on_soft_end(ev('soft_end', 2.0))
        finalise(s, 'Dijkstra algorithm समझाओ')
        s.on_hard_end(ev('hard_end', 2.25))
        await settle(0.3)
        g = s.gen
        assert s.tutor_active() and s.ws.audio
        s.on_start(ev('start', 3.0))
        pause = s.ws.kinds('barge')
        await settle(0.01)
        assert s.ws.kinds('barge')[0]['phase'] == 'pause' and not g.flow.is_set()
        sent_at_pause = len(s.ws.audio)
        await settle(0.05)
        assert len(s.ws.audio) == sent_at_pause                     # server holds audio while paused
        s.confirm_barge('speech_duration')
        await settle(0.05)
        cut = [m for m in s.ws.kinds('barge') if m['phase'] == 'cut'][0]
        assert cut['fence'] == g.id + 1 and g.cancelled
        assert len([a for a in s.ws.audio if a[0] == g.id]) == sent_at_pause   # zero stale frames sent
        assert pause is not None
    asyncio.run(go())


def test_short_noise_barge_is_rejected_and_playback_resumes():
    async def go():
        s = make_session()
        s.on_start(ev('start', 1.0))
        s.on_soft_end(ev('soft_end', 2.0))
        finalise(s, 'Big-O notation क्या है?')
        s.on_hard_end(ev('hard_end', 2.25))
        await settle(0.05)
        g = s.gen
        s.on_start(ev('start', 3.0))
        s.on_soft_end(ev('soft_end', 3.25, ms=96.0))                 # a cough: under barge_confirm_ms
        await settle(0.02)
        phases = [m['phase'] for m in s.ws.kinds('barge')]
        assert phases == ['pause', 'resume'] and g.flow.is_set() and not g.cancelled
        s.on_hard_end(ev('hard_end', 3.6))
        assert s.gen is g                                            # no new turn from the cough
    asyncio.run(go())


def test_filler_only_utterance_is_ignored():
    async def go():
        s = make_session()
        s.on_start(ev('start', 1.0))
        s.on_soft_end(ev('soft_end', 2.0))
        finalise(s, 'हाँ। हाँ।')
        s.on_hard_end(ev('hard_end', 2.25))
        await settle(0.05)
        assert s.gen is None and s.ws.kinds('ignored')
    asyncio.run(go())


def test_barge_during_thinking_merges_question():
    """Learner adds to the question before hearing anything: the cut turn's text is merged."""
    async def go():
        s = make_session()
        s.on_start(ev('start', 1.0))
        s.on_soft_end(ev('soft_end', 2.0))
        finalise(s, 'Dijkstra algorithm')
        s.on_hard_end(ev('hard_end', 2.25))
        first = s.gen
        s.on_start(ev('start', 2.5))          # before any audio became audible
        s.confirm_barge('speech_duration')
        s.on_soft_end(ev('soft_end', 3.5))
        finalise(s, 'negative weights के साथ काम करता है क्या?')
        s.on_hard_end(ev('hard_end', 3.75))
        await settle(0.1)
        assert first.cancelled
        assert s.gen.question.startswith('Dijkstra algorithm') and 'negative weights' in s.gen.question
    asyncio.run(go())
