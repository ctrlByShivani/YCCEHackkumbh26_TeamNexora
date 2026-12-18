"""ED-02 Code-Mixed STEM Stress Suite (reproducible, headless, real time).

A virtual learner streams 20 ms mic frames in real time to the running engine over the same
WebSocket protocol as the browser, with continuous 10 dB SNR classroom noise and residual
tutor echo, and plays the tutor audio through a virtual real-time player with the same turn
fence as the browser worklet. Measures:

  * TTFA: vad.speech_end (server event time) -> first tutor sample output by the player
  * barge-in cutoff: vad.speech_start of an interruption -> player output silent;
    stale audio = samples of a cut turn output after the cut (must be 0)
  * false triggers: speech_start / answers during noise-only periods and tutor echo
  * term recall: 25 embedded English STEM terms, STT with vs without keyterm prompting

Usage (engine must be running:  python -m ed02):
  .venv\\Scripts\\python.exe -m ed02.suite                 # full suite
  .venv\\Scripts\\python.exe -m ed02.suite --only recall   # STT keyterm ablation only
"""
from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import struct
import sys
import time
from collections import deque
from pathlib import Path

import aiohttp
import numpy as np

from protocol import GLOSSARY, keyterms as glossary_keyterms

from .config import PKG_DIR, SAMPLE_RATE, SETTINGS
from .fixtures import HUMAN, SYN, active_rms, build, corpus, load
from .providers import SarvamSTT
from .textproc import term_hits

UP = struct.Struct('<If')
DOWN = struct.Struct('<IHH')
FRAME = 320
SPEECH_LEVEL = 0.1          # -20 dBFS active-speech RMS for every learner utterance
RESULTS = PKG_DIR / 'results'


def pct(values, p):
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    return round(v[max(0, int(np.ceil(len(v) * p)) - 1)], 1)


def session_glossary() -> list[str]:
    """The 50-term topic glossary injected mid-session (generic STEM list, not per utterance)."""
    terms = list(glossary_keyterms('Auto', ''))
    for subject in ('Computer Science', 'Physics', 'Maths', 'Chemistry'):
        for t in GLOSSARY[subject]:
            if t not in terms:
                terms.append(t)
    return terms[:50]


# =====================================================================================
class Player:
    """Real-time virtual speaker with the browser worklet's semantics."""

    def __init__(self):
        self.q: deque[tuple[int, np.ndarray]] = deque()
        self.fence = 0
        self.paused = False
        self.started: dict[int, float] = {}
        self.played: dict[int, int] = {}
        self.history = deque(maxlen=10)
        self.stale_played = 0
        self.stale_dropped = 0
        self.t_silence: float | None = None
        self.pause_pending = False
        self.was_playing = False
        self.drained_cb = None
        self.start_cb = None
        self.last_turn = None

    def enqueue(self, turn: int, pcm: np.ndarray):
        if turn < self.fence:
            self.stale_dropped += 1
            return
        self.q.append((turn, pcm))

    def pause(self):
        self.paused = True
        self.pause_pending = True

    def resume(self):
        self.paused = False

    def cut(self, fence: int):
        self.fence = max(self.fence, fence)
        before = len(self.q)
        self.q = deque(x for x in self.q if x[0] >= self.fence)
        self.stale_dropped += before - len(self.q)
        self.paused = False

    def tick(self, now: float) -> np.ndarray:
        out = np.zeros(FRAME, np.float32)
        if self.pause_pending:
            self.pause_pending = False
            self.t_silence = now            # this tick is the first silent output frame
        if not self.paused:
            n = 0
            while n < FRAME and self.q:
                turn, pcm = self.q[0]
                if turn < self.fence:
                    self.q.popleft()
                    continue
                take = min(FRAME - n, len(pcm))
                out[n:n + take] = pcm[:take]
                if turn not in self.started:
                    self.started[turn] = now + n / SAMPLE_RATE
                    if self.start_cb:
                        self.start_cb(turn, self.started[turn])
                self.played[turn] = self.played.get(turn, 0) + take
                self.last_turn = turn
                n += take
                if take == len(pcm):
                    self.q.popleft()
                else:
                    self.q[0] = (turn, pcm[take:])
            playing = n > 0
            if self.was_playing and not playing and not self.q and self.drained_cb:
                self.drained_cb(self.last_turn)
            self.was_playing = playing
        self.history.append(float(np.sqrt(np.mean(out ** 2))))
        return out

    def ref_level(self) -> float:
        return max(self.history) if self.history else 0.0


class VirtualLearner:
    def __init__(self, url: str, language: str, keyterms: list[str] | None, noise: np.ndarray,
                 noise_level: float, echo_db: float):
        self.url, self.language, self.keyterms = url, language, keyterms
        self.noise, self.noise_level = noise / (np.sqrt(np.mean(noise ** 2)) + 1e-9) * noise_level, noise_level
        self.noise_pos = 0
        self.echo_gain = 10 ** (echo_db / 20) if echo_db > -90 else 0.0
        self.echo_line: deque[np.ndarray] = deque([np.zeros(FRAME, np.float32)] * 4)   # ~80 ms acoustic delay
        self.inject_q: deque[np.ndarray] = deque()
        self.inject_meta: list[dict] = []
        self.player = Player()
        self.events: list[dict] = []
        self.cond = asyncio.Condition()
        self.ws = None
        self.seq = 0

    async def connect(self, http: aiohttp.ClientSession):
        self.ws = await http.ws_connect(self.url, max_msg_size=0)
        hello = {'type': 'hello', 'language': self.language, 'client': 'suite'}
        if self.keyterms is not None:
            hello['keyterms'] = self.keyterms
        await self.ws.send_str(json.dumps(hello))
        self.player.start_cb = self._on_start
        self.player.drained_cb = self._on_drained
        self.tasks = [asyncio.create_task(self._rx()), asyncio.create_task(self._mic())]
        self.ready = await self.wait_for(lambda e: e['type'] == 'ready', 15)

    def _on_start(self, turn: int, t: float):
        end = self.last_speech_end()
        ttfa = None if end is None else (t - end) * 1000
        asyncio.get_running_loop().create_task(self.ws.send_str(json.dumps(
            {'type': 'playback', 'event': 'start', 'turn': turn, 't_audible_server': t * 1000, 'ttfa_ms': ttfa})))

    def _on_drained(self, turn):
        asyncio.get_running_loop().create_task(self.ws.send_str(json.dumps(
            {'type': 'playback', 'event': 'drained', 'turn': turn})))

    def last_speech_end(self) -> float | None:
        for e in reversed(self.events):
            if e['type'] == 'vad' and e.get('state') == 'speech_end' and not e.get('rejected'):
                return e['t'] / 1000
        return None

    async def _rx(self):
        async for msg in self.ws:
            now = time.time()
            if msg.type == aiohttp.WSMsgType.BINARY:
                turn, chunk, _ = DOWN.unpack_from(msg.data)
                pcm = np.frombuffer(msg.data[DOWN.size:], '<i2').astype(np.float32) / 32768
                self.player.enqueue(turn, pcm)
                continue
            if msg.type != aiohttp.WSMsgType.TEXT:
                break
            e = json.loads(msg.data)
            e['recv'] = now
            if e['type'] == 'barge':
                if e['phase'] == 'pause':
                    self.player.pause()
                elif e['phase'] == 'cut':
                    self.player.cut(e['fence'])
                elif e['phase'] == 'resume':
                    self.player.resume()
            if e['type'] in ('vad_level', 'pong'):
                continue
            self.events.append(e)
            async with self.cond:
                self.cond.notify_all()

    async def _mic(self):
        winmm = getattr(ctypes, 'windll', None)
        if winmm:
            ctypes.windll.winmm.timeBeginPeriod(1)
        t0 = time.perf_counter()
        wall0 = time.time()
        n = 0
        while True:
            target = t0 + n * FRAME / SAMPLE_RATE
            delay = target - time.perf_counter()
            if delay > 0:
                await asyncio.sleep(delay)
            now = wall0 + (time.perf_counter() - t0)
            out = self.player.tick(now)
            self.echo_line.append(out)
            echo = self.echo_line.popleft() * self.echo_gain
            if self.noise_pos + FRAME > len(self.noise):
                self.noise_pos = 0
            frame = self.noise[self.noise_pos:self.noise_pos + FRAME] + echo
            self.noise_pos += FRAME
            if self.inject_q:
                chunk = self.inject_q.popleft()
                frame = frame + chunk
                meta = self.inject_meta[-1]
                if 'onset' not in meta:
                    meta['onset'] = now
                if not self.inject_q:
                    meta['offset'] = now + FRAME / SAMPLE_RATE
            pcm = (np.clip(frame, -1, 1) * 32767).astype('<i2').tobytes()
            self.seq += 1
            await self.ws.send_bytes(UP.pack(self.seq, self.player.ref_level()) + pcm)
            n += 1

    def inject(self, speech: np.ndarray, label: str) -> dict:
        speech = speech / (active_rms(speech) + 1e-9) * SPEECH_LEVEL
        pad = (-len(speech)) % FRAME
        speech = np.concatenate([speech, np.zeros(pad, np.float32)])
        meta = {'label': label, 'queued': time.time()}
        self.inject_meta.append(meta)
        for i in range(0, len(speech), FRAME):
            self.inject_q.append(speech[i:i + FRAME])
        return meta

    async def wait_for(self, pred, timeout: float, since: float = 0.0) -> dict | None:
        deadline = time.time() + timeout
        async with self.cond:
            while True:
                for e in self.events:
                    if e['recv'] >= since and pred(e):
                        return e
                remaining = deadline - time.time()
                if remaining <= 0:
                    return None
                try:
                    await asyncio.wait_for(self.cond.wait(), remaining)
                except TimeoutError:
                    return None

    async def wait_until(self, pred, timeout: float, poll: float = 0.02) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            if pred():
                return True
            await asyncio.sleep(poll)
        return False

    async def wait_turn_done(self, turn: int, timeout: float = 40):
        """Wait until the tutor finished generating `turn` and the player has played it out."""
        await self.wait_for(lambda e: e['type'] == 'tutor' and e.get('turn') == turn, timeout)
        await self.wait_until(lambda: not self.player.q, timeout)
        await asyncio.sleep(0.3)

    async def close(self):
        for t in self.tasks:
            t.cancel()
        await self.ws.close()


# =====================================================================================
async def run_pipeline(args, utts, audio, glossary) -> dict:
    noise = load(SYN / 'classroom_noise.wav')
    noise_level = SPEECH_LEVEL / 10 ** (args.snr / 20)
    interrupts = [load(p) for p in sorted(SYN.glob('int*.wav'))]
    rows, barges, idle = [], [], {}
    async with aiohttp.ClientSession() as http:
        vl = VirtualLearner(args.url, args.language, [], noise, noise_level, args.echo_db)
        await vl.connect(http)
        # mid-session keyterm injection (provider acknowledged)
        await asyncio.sleep(1.0)
        t_inj = time.time()
        await vl.ws.send_str(json.dumps({'type': 'keyterms', 'terms': glossary}))
        await asyncio.sleep(1.5)

        # -- noise-only false-trigger window (idle, no tutor audio)
        t_idle0 = time.time()
        await asyncio.sleep(args.idle_noise)
        idle = {'seconds': args.idle_noise,
                'speech_starts': sum(1 for e in vl.events if e['type'] == 'vad' and e.get('state') == 'speech_start'
                                     and e['recv'] >= t_idle0),
                'answers': sum(1 for e in vl.events if e['type'] == 'final' and e['recv'] >= t_idle0)}
        print('idle noise:', idle, flush=True)

        for i, u in enumerate(utts):
            await vl.wait_until(lambda: not vl.player.q and not vl.inject_q, 30)
            await asyncio.sleep(1.0)
            barge_case = args.barge and i % 2 == 1
            meta = vl.inject(audio[u['id']], u['id'])
            t_q = meta['queued']
            end_ev = await vl.wait_for(lambda e: e['type'] == 'vad' and e.get('state') == 'speech_end'
                                       and not e.get('rejected'), 20, since=t_q)
            played_before = set(vl.player.started)
            ok = await vl.wait_until(lambda: set(vl.player.started) - played_before, 15) if end_ev else False
            row = {'id': u['id'], 'language': u['language'], 'terms': u['terms'], 'reference': u['text']}
            if not ok:
                row['error'] = 'no answer audio'
                rows.append(row)
                print(u['id'], 'ERROR no answer audio', flush=True)
                continue
            turn = min(set(vl.player.started) - played_before)
            final_ev = next(e for e in reversed(vl.events) if e['type'] == 'final' and e['turn'] == turn)
            end_ev = next(e for e in reversed(vl.events) if e['type'] == 'vad' and e.get('state') == 'speech_end'
                          and not e.get('rejected') and e['recv'] <= vl.player.started[turn])
            met = await vl.wait_for(lambda e: e['type'] == 'turn_metrics' and e['turn'] == turn, 1, since=t_q)
            t_end = end_ev['t'] / 1000
            row.update({
                'turn': turn, 'transcript': final_ev['text'], 'raw_transcript': final_ev.get('raw'),
                'lang_detected': final_ev.get('lang'), 'code_mix': final_ev.get('code_mix'),
                'preemptive': final_ev.get('preemptive'),
                'true_end_to_vad_end_ms': round((t_end - meta.get('offset', t_end)) * 1000, 1),
                'ttfa_ms': round((vl.player.started[turn] - t_end) * 1000, 1) if ok else None,
                'metrics': met,
                'raw_hits': term_hits(final_ev.get('raw') or '', u['terms']),
                'hits': term_hits(final_ev['text'], u['terms']),
            })
            print(f"{u['id']} {u['language']} ttfa={row['ttfa_ms']}ms pre={row['preemptive']} "
                  f"hits={len(row['hits'])}/{len(u['terms'])} :: {final_ev['text']}", flush=True)

            if barge_case and ok:
                k = len(barges) % len(interrupts)
                await vl.wait_until(lambda: vl.player.played.get(turn, 0) >= int(args.barge_after * SAMPLE_RATE), 15)
                if not vl.player.q:
                    print('  (answer too short to interrupt)', flush=True)
                else:
                    vl.player.t_silence = None
                    imeta = vl.inject(interrupts[k], f'int{k:02d}')
                    t_i = imeta['queued']
                    pause = await vl.wait_for(lambda e: e['type'] == 'barge' and e['phase'] == 'pause', 3, since=t_i)
                    cut = await vl.wait_for(lambda e: e['type'] == 'barge' and e['phase'] in ('cut', 'resume'), 5, since=t_i)
                    await vl.wait_until(lambda: vl.player.t_silence is not None, 1)
                    b = {'turn': turn, 'interrupt': imeta['label']}
                    if pause:
                        ts = pause['t_start'] / 1000
                        b.update({
                            'onset_to_speech_start_ms': round((ts - imeta['onset']) * 1000, 1),
                            'cutoff_ms': round((vl.player.t_silence - ts) * 1000, 1) if vl.player.t_silence else None,
                            'confirmed': bool(cut and cut['phase'] == 'cut'),
                            'confirm_ms': round(cut['t_confirm'] - pause['t_start'], 1) if cut and cut['phase'] == 'cut' else None,
                        })
                        played_at_cut = vl.player.played.get(turn, 0)
                        await asyncio.sleep(0.6)
                        b['stale_samples_after_cut'] = vl.player.played.get(turn, 0) - played_at_cut
                        b['stale_frames_dropped'] = vl.player.stale_dropped
                    else:
                        b['missed'] = True
                    # answer to the interruption
                    before2 = set(vl.player.started)
                    ok2 = await vl.wait_until(lambda: set(vl.player.started) - before2, 20)
                    if ok2:
                        t2 = min(set(vl.player.started) - before2)
                        f2 = next(e for e in reversed(vl.events) if e['type'] == 'final' and e['turn'] == t2)
                        e2 = next(e for e in reversed(vl.events) if e['type'] == 'vad' and e.get('state') == 'speech_end'
                                  and not e.get('rejected') and e['recv'] <= vl.player.started[t2])
                        b['followup_text'] = f2['text']
                        b['followup_merged_prefix'] = len(f2['text']) > 0 and u['text'][:6] in f2['text']
                        b['followup_ttfa_ms'] = round((vl.player.started[t2] - e2['t'] / 1000) * 1000, 1) if ok2 else None
                        await vl.wait_turn_done(t2)
                    barges.append(b)
                    print(f"  BARGE cutoff={b.get('cutoff_ms')}ms detect={b.get('onset_to_speech_start_ms')}ms "
                          f"confirmed={b.get('confirmed')} stale={b.get('stale_samples_after_cut')} "
                          f"followup_ttfa={b.get('followup_ttfa_ms')}", flush=True)
            rows.append(row)
            if not barge_case:
                await vl.wait_turn_done(turn)

        await asyncio.sleep(1.0)
        injected_onsets = [m['onset'] for m in vl.inject_meta if 'onset' in m]
        unexplained = [e for e in vl.events if e['type'] == 'vad' and e.get('state') == 'speech_start'
                       and e['recv'] >= t_idle0 + args.idle_noise
                       and not any(-0.3 <= e['t'] / 1000 - o <= 1.5 for o in injected_onsets)]
        false_barge = [e for e in vl.events if e['type'] == 'barge' and e['phase'] == 'pause'
                       and not any(-0.3 <= e['t_start'] / 1000 - o <= 1.5 for o in injected_onsets)]
        acks = [e for e in vl.events if e['type'] == 'keyterms_ack' and e['recv'] >= t_inj]
        await vl.close()
    return {'rows': rows, 'barges': barges, 'idle_noise': idle,
            'providers': (vl.ready or {}).get('providers'), 'gpu': (vl.ready or {}).get('gpu'),
            'false_speech_starts_during_session': len(unexplained),
            'false_barge_pauses': len(false_barge),
            'stale_samples_played_total': sum(b.get('stale_samples_after_cut') or 0 for b in barges),
            'keyterm_injection': {'terms': len(glossary), 'provider_acks': len(acks)}}


STT_TIER: list = [None]        # set from --stt or the engine's /health so the ablation measures the tier in use


async def stt_once(http, lang, pcm16: bytes, terms: list[str] | None, attempts: int = 4) -> str:
    """One transcription on the configured STT (Sarvam realtime, or Faster-Whisper when
    ED02_STT=whisper / no key) with or without the keyterm glossary."""
    for attempt in range(attempts):
        errors: list[str] = []
        on_ev = lambda k, d: errors.append(d.get('message', '')) if k == 'stt_error' else None  # noqa: E731
        tier = STT_TIER[0] or SETTINGS.stt_choice()
        if tier == 'whisper':
            from .local_stt import WhisperSTT
            stt = WhisperSTT(SETTINGS, lang, terms or [], on_ev)
        elif tier == 'groq':
            from .local_stt import GroqWhisperSTT
            stt = GroqWhisperSTT(http, SETTINGS, lang, terms or [], on_ev)
        elif tier == 'gemini':
            from .local_stt import GeminiSTT
            stt = GeminiSTT(http, SETTINGS, lang, terms or [], on_ev)
        else:
            stt = SarvamSTT(http, SETTINGS, lang, terms or [], on_ev)
            stt._reconnect = _no_reconnect          # one clean socket per measurement
        await stt.connect()
        try:
            seg = stt.start_segment(b'')
            for i in range(0, len(pcm16), 3200):           # 100 ms chunks at ~5x real time
                stt.push(pcm16[i:i + 3200])
                await asyncio.sleep(0.02)
            stt.end_segment()
            await asyncio.wait_for(seg.done.wait(), 10)
        finally:
            await stt.close()
        fatal = [e for e in errors if 'credit' in e.lower()]
        if fatal:
            raise RuntimeError(f'Sarvam: {fatal[0]}')
        if seg.text or not errors:
            return seg.text
        await asyncio.sleep(2.0 * (attempt + 1))           # rate limited: back off and retry
    return ''


async def _no_reconnect():
    return None


async def run_recall(args, utts, audio, glossary) -> dict:
    noise = load(SYN / 'classroom_noise.wav')
    rng = np.random.default_rng(SETTINGS.seed)
    rows = []
    async with aiohttp.ClientSession() as http:
        for i, u in enumerate(utts):
            s = audio[u['id']] / (active_rms(audio[u['id']]) + 1e-9) * SPEECH_LEVEL
            lead = np.zeros(4800, np.float32)
            s = np.concatenate([lead, s, lead])
            start = int(rng.integers(0, len(noise) - len(s)))
            nz = noise[start:start + len(s)]
            nz = nz / (np.sqrt(np.mean(nz ** 2)) + 1e-9) * SPEECH_LEVEL / 10 ** (args.snr / 20)
            mix = np.clip(s + nz, -1, 1)
            pcm = (mix * 32767).astype('<i2').tobytes()
            res = {}
            order = ['none', 'keyterms'] if i % 2 == 0 else ['keyterms', 'none']
            for cond in order:
                res[cond] = await stt_once(http, args.language, pcm, None if cond == 'none' else glossary)
            row = {'id': u['id'], 'language': u['language'], 'terms': u['terms'],
                   'none': res['none'], 'keyterms': res['keyterms'],
                   'hits_none': term_hits(res['none'], u['terms']),
                   'hits_keyterms': term_hits(res['keyterms'], u['terms'])}
            rows.append(row)
            print(f"recall {u['id']}: none {len(row['hits_none'])}/{len(u['terms'])} "
                  f"keyterms {len(row['hits_keyterms'])}/{len(u['terms'])} | {res['keyterms']}", flush=True)
    total = sum(len(r['terms']) for r in rows)
    return {'rows': rows, 'total_terms': total,
            'recall_none': round(sum(len(r['hits_none']) for r in rows) / total, 4),
            'recall_keyterms': round(sum(len(r['hits_keyterms']) for r in rows) / total, 4)}


def summarise(pipe: dict | None, recall: dict | None, args) -> dict:
    out: dict = {'snr_db': args.snr, 'echo_db': args.echo_db, 'language_code': args.language,
                 'source': 'human' if args.human else 'synthetic (Bulbul learner voices, not tutor voice)'}
    if pipe:
        ttfa = [r['ttfa_ms'] for r in pipe['rows'] if r.get('ttfa_ms') is not None]
        fu = [b['followup_ttfa_ms'] for b in pipe['barges'] if b.get('followup_ttfa_ms') is not None]
        cut = [b['cutoff_ms'] for b in pipe['barges'] if b.get('cutoff_ms') is not None]
        det = [b['onset_to_speech_start_ms'] for b in pipe['barges'] if b.get('onset_to_speech_start_ms') is not None]
        srv = [r['metrics']['server_ttfa_ms'] for r in pipe['rows'] if r.get('metrics') and r['metrics'].get('server_ttfa_ms') is not None]
        hang = [r['true_end_to_vad_end_ms'] for r in pipe['rows'] if r.get('true_end_to_vad_end_ms') is not None]
        terms = sum(len(r['terms']) for r in pipe['rows'])
        out['pipeline'] = {
            'utterances': len(pipe['rows']), 'answered': len(ttfa),
            'ttfa_p50_ms': pct(ttfa, .5), 'ttfa_p95_ms': pct(ttfa, .95), 'ttfa_max_ms': pct(ttfa, 1),
            'ttfa_all_turns_p50_ms': pct(ttfa + fu, .5), 'ttfa_all_turns_p95_ms': pct(ttfa + fu, .95),
            'server_ttfa_p50_ms': pct(srv, .5),
            'true_speech_end_to_vad_end_p50_ms': pct(hang, .5),
            'preemptive_share': round(sum(1 for r in pipe['rows'] if r.get('preemptive')) / max(1, len(pipe['rows'])), 2),
            'barge_tests': len(pipe['barges']),
            'barge_detected': sum(1 for b in pipe['barges'] if not b.get('missed')),
            'barge_cutoff_p50_ms': pct(cut, .5), 'barge_cutoff_max_ms': pct(cut, 1),
            'barge_onset_to_speech_start_p50_ms': pct(det, .5),
            'stale_samples_played_total': pipe['stale_samples_played_total'],
            'pipeline_term_recall_raw': round(sum(len(r.get('raw_hits', [])) for r in pipe['rows']) / max(1, terms), 4),
            'pipeline_term_recall_corrected': round(sum(len(r.get('hits', [])) for r in pipe['rows']) / max(1, terms), 4),
            'idle_noise': pipe['idle_noise'],
            'false_speech_starts_during_session': pipe['false_speech_starts_during_session'],
            'false_barge_pauses': pipe['false_barge_pauses'],
            'keyterm_injection': pipe['keyterm_injection'],
            'providers': pipe.get('providers'),
            'languages_detected': sorted({r.get('lang_detected') for r in pipe['rows'] if r.get('lang_detected')}),
        }
    if recall:
        out['recall'] = {k: v for k, v in recall.items() if k != 'rows'}
    return out


async def main():
    sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', default=f'ws://{SETTINGS.host}:{SETTINGS.port}/ws')
    ap.add_argument('--only', choices=['pipeline', 'recall'])
    ap.add_argument('--stt', choices=['sarvam', 'groq', 'gemini', 'whisper'], help='STT tier for the recall ablation (default: what the engine reports on /health)')
    ap.add_argument('--snr', type=float, default=10.0)
    ap.add_argument('--echo-db', type=float, default=-25.0, help='residual tutor echo in the mic (dB)')
    ap.add_argument('--language', default='hi-IN', help='STT session language code')
    ap.add_argument('--idle-noise', type=float, default=20.0)
    ap.add_argument('--barge-after', type=float, default=1.2, help='seconds of answer heard before interrupting')
    ap.add_argument('--no-barge', dest='barge', action='store_false')
    ap.add_argument('--human', action='store_true', help='use recordings in ed02/data/human/<id>.wav')
    ap.add_argument('--limit', type=int, default=0)
    args = ap.parse_args()
    STT_TIER[0] = args.stt
    if not args.stt:
        try:
            import urllib.request
            health = args.url.replace('ws://', 'http://').replace('wss://', 'https://').rsplit('/ws', 1)[0] + '/health'
            with urllib.request.urlopen(health, timeout=5) as r:
                STT_TIER[0] = json.load(r)['providers']['stt']['primary']
        except Exception:  # noqa: BLE001
            STT_TIER[0] = None
    await build()
    c = corpus()
    utts = c['utterances'][:args.limit] if args.limit else c['utterances']
    src = HUMAN if args.human else SYN
    audio = {u['id']: load(src / f"{u['id']}.wav") for u in utts}
    glossary = session_glossary()
    missing = [t for t in c['terms'] if t not in glossary]
    print(f'glossary: {len(glossary)} terms; target terms not in glossary: {missing}', flush=True)
    pipe = recall = None
    if args.only in (None, 'pipeline'):
        pipe = await run_pipeline(args, utts, audio, glossary)
    if args.only in (None, 'recall'):
        recall = await run_recall(args, utts, audio, glossary)
    summary = summarise(pipe, recall, args)
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    path = RESULTS / f'suite-{stamp}.json'
    path.write_text(json.dumps({'summary': summary, 'pipeline': pipe, 'recall': recall,
                                'glossary': glossary, 'args': vars(args)}, ensure_ascii=False, indent=1),
                    encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print('results:', path)


if __name__ == '__main__':
    asyncio.run(main())
