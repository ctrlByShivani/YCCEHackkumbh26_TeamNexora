"""The per-turn TTS degradation chain (Sarvam socket -> Edge -> browser speech), offline."""
from __future__ import annotations

import asyncio
import time

from ed02 import session as sess
from ed02.session import Gen, TTSTurn


class FakeSock:
    """A TTS socket that can fail on send, fail mid-stream, or never produce audio."""
    def __init__(self, mode='ok', per_chunk=3200):
        self.mode, self.per_chunk = mode, per_chunk
        self.sent, self.done, self.closed = [], False, False

    async def send(self, text):
        if self.mode == 'send_fail':
            raise RuntimeError('socket gone')
        self.sent.append(text)

    def end_input(self):
        self.done = True

    async def close(self):
        self.closed = True

    async def audio(self):
        i = 0
        while True:
            if i < len(self.sent):
                if self.mode == 'stream_fail' and i == 1:
                    raise RuntimeError('provider reset')
                if self.mode == 'silent':
                    await asyncio.sleep(0.05)
                    continue
                yield i, bytes(self.per_chunk)
                i += 1
                continue
            if self.done:
                return
            await asyncio.sleep(0.005)


class FakePool:
    def __init__(self, sock):
        self.sock = sock

    async def get(self, lang):
        return self.sock, True

    async def close(self):
        pass


class FakeSession:
    def __init__(self, sock, mode='sarvam'):
        self.s = type('S', (), {'edge_rate': '+0%', 'tts_model': 'bulbul:v4-flash'})()
        self.tts = FakePool(sock)
        self.tts_mode = mode
        self.events, self.forwarded, self.tasks = [], [], set()
        self.providers = {'stt': '', 'llm': '', 'tts': ''}
        self.fence = 0
        self.tts_primary, self.tts_degraded_at = mode, 0.0
        self.http = None

    def spawn(self, coro):
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)
        return t

    def gen_event(self, g, kind, payload):
        self.events.append((kind, payload))

    def event(self, kind, payload=None):
        self.events.append((kind, payload))

    def run_log(self, rec):
        pass

    def turn_metrics(self, g):
        return {'turn': g.id}

    def provider_event(self, component, name, reason):
        self.providers[component] = name
        self.events.append(('provider', {'component': component, 'name': name, 'reason': reason}))

    degrade_tts = sess.Session.degrade_tts
    maybe_restore_tts = sess.Session.maybe_restore_tts
    providers_name_for = sess.Session.providers_name_for
    TTS_RETRY_AFTER = sess.Session.TTS_RETRY_AFTER

    async def _forward(self, g, chunk, pcm):
        if g.audio_samples_sent == 0:
            g.marks['first_audio_sent'] = time.time()
        g.audio_samples_sent += len(pcm) // 2
        self.forwarded.append((chunk, len(pcm)))


def make_gen():
    g = Gen(id=1, utt=None, question="q", lang="hi-IN", code_mix=0.3)
    g.released.set()
    return g


def run_turn(sock, chunks, mode='sarvam', edge_factory=None, monkeypatch=None):
    async def run():
        ss = FakeSession(sock, mode)
        if edge_factory is not None:
            monkeypatch.setattr(sess, 'EdgeTTSStream', lambda s, lang: edge_factory())
        g = make_gen()
        t = TTSTurn(ss, g)
        await t.open()
        for c in chunks:
            await t.send(c)
        await t.finish()
        await t.close()
        for task in list(ss.tasks):
            task.cancel()
        return ss, g, t
    return asyncio.run(run())


def test_happy_path_forwards_every_chunk_in_order():
    ss, g, t = run_turn(FakeSock(), ['a', 'b', 'c'])
    assert [c for c, _ in ss.forwarded] == [0, 1, 2] and g.audio_samples_sent == 3 * 1600
    assert ss.tts_mode == 'sarvam' and not g.local_speech and 'first_audio_sent' in g.marks


def test_send_failure_moves_to_edge_and_resends(monkeypatch):
    edge = FakeSock()
    ss, g, t = run_turn(FakeSock('send_fail'), ['a', 'b'], edge_factory=lambda: edge, monkeypatch=monkeypatch)
    assert ss.tts_mode == 'edge' and edge.sent == ['a', 'b'] and g.tts_name == 'edge'
    assert [c for c, _ in ss.forwarded] == [0, 1]
    assert any(k == 'provider' and p['component'] == 'tts' for k, p in ss.events)


def test_stream_failure_resumes_from_undelivered_chunk(monkeypatch):
    edge = FakeSock()
    ss, g, t = run_turn(FakeSock('stream_fail', per_chunk=32000), ['a', 'b', 'c'], edge_factory=lambda: edge, monkeypatch=monkeypatch)
    assert edge.sent == ['b', 'c']                     # chunk 0 (1 s of audio) was already delivered by Sarvam
    assert sorted({c for c, _ in ss.forwarded}) == [0, 1, 2]


def test_edge_failure_falls_through_to_browser_speech(monkeypatch):
    ss, g, t = run_turn(FakeSock('send_fail'), ['a', 'b'], edge_factory=lambda: FakeSock('send_fail'), monkeypatch=monkeypatch)
    assert ss.tts_mode == 'browser' and g.local_speech
    spoken = [p for k, p in ss.events if k == 'tutor_chunk' and p.get('speak')]
    assert [p['text'] for p in spoken] == ['a', 'b'] and spoken[0]['lang'] == 'hi-IN'
    assert ss.forwarded == []


def test_silent_provider_is_abandoned_by_the_watchdog(monkeypatch):
    monkeypatch.setattr(TTSTurn, 'FIRST_AUDIO_DEADLINE', {'sarvam': 0.15, 'edge': 0.15})
    edge = FakeSock()
    ss, g, t = run_turn(FakeSock('silent'), ['a'], edge_factory=lambda: edge, monkeypatch=monkeypatch)
    assert ss.tts_mode == 'edge' and edge.sent == ['a'] and ss.forwarded == [(0, 3200)]
    assert g.marks['tts_switches'][0].startswith('no audio within')


def test_browser_mode_from_the_start():
    ss, g, t = run_turn(FakeSock(), ['x'], mode='browser')
    assert g.local_speech and ss.events[0][0] == 'turn_metrics' and ss.events[1][1]['speak'] is True


def test_short_cut_clause_is_repeated_on_the_new_voice(monkeypatch):
    edge = FakeSock()
    ss, g, t = run_turn(FakeSock('stream_fail', per_chunk=3200), ['a', 'b'], edge_factory=lambda: edge, monkeypatch=monkeypatch)
    assert edge.sent == ['a', 'b']                     # only 0.1 s of 'a' was heard: say it again


def test_primary_is_retried_after_cool_down(monkeypatch):
    async def run():
        good = FakeSock()
        ss = FakeSession(FakeSock('send_fail'), 'sarvam')
        monkeypatch.setattr(sess, 'EdgeTTSStream', lambda s, lang: FakeSock())
        monkeypatch.setattr(sess, 'TTSPool', lambda http, s: FakePool(good))
        g = make_gen(); t = TTSTurn(ss, g); await t.open(); await t.send('a'); await t.finish(); await t.close()
        assert ss.tts_mode == 'edge'
        g2 = make_gen(); t2 = TTSTurn(ss, g2)            # still inside the cool-down: stays on edge
        assert ss.tts_mode == 'edge'
        await t2.close()
        ss.tts_degraded_at -= 100
        g3 = make_gen(); t3 = TTSTurn(ss, g3); await t3.open(); await t3.send('b'); await t3.finish(); await t3.close()
        assert ss.tts_mode == 'sarvam' and good.sent == ['b']
        for task in list(ss.tasks):
            task.cancel()
    asyncio.run(run())
