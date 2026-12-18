"""One full-duplex tutoring session over a WebSocket.

Uplink   : binary frames  [u32 seq][f32 playback_ref_level][PCM16 16 kHz mono, 20 ms]
           JSON control   hello / keyterms / topic / ping / playback / reset
Downlink : binary audio   [u32 turn][u16 chunk][u16 flags][PCM16 16 kHz mono, <=100 ms]
           JSON events    vad / partial / final / tutor / card / barge / turn_metrics / ...

Latency design (all timestamps are server wall-clock seconds, time.time()):
  * Our Silero endpointer owns turn-taking; STT runs in manual-endpointing mode, so the
    STT segment is closed at a 200 ms *soft* end and the final transcript is usually back
    before the *hard* end (vad.speech_end). Generation starts on that final
    ("preemptive generation"), but no audio leaves the server before vad.speech_end.
    If the learner resumes speaking in the gap, the preemptive turn is discarded silently.
  * Barge-in: on vad.speech_start while the tutor is audible, the client pauses playback
    instantly (cutoff) and the server holds audio. If the speech is confirmed (>=220 ms or a
    non-empty partial) the turn fence advances: the client drops every buffered/arriving
    frame of the old turn (zero stale audio) and the server cancels LLM+TTS. A cough is
    rejected at the soft end and playback resumes where it paused.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import struct
import time
from dataclasses import dataclass, field

import aiohttp
from fastapi import WebSocket

from protocol import keyterms as glossary_keyterms
from rag import format_rag_context, retrieve_stem_passages
from stem import correct_technical_terms
from verifier import verify_question_math

from .companion import card_messages, parse_card
from .config import DOWNLINK_CHUNK, LANGUAGES, Settings
from .local_stt import GeminiSTT, GroqWhisperSTT, WhisperSTT
from .local_stt import device as whisper_device
from .providers import HedgedLLM, SarvamSTT, Segment, TTSPool
from .textproc import Chunker, detect_language
from .tts_fallback import EdgePool, EdgeTTSStream
from .vad import Endpointer, VADEvent, hangover_for

log = logging.getLogger('ed02.session')
UP_HDR = struct.Struct('<If')
DOWN_HDR = struct.Struct('<IHH')
MAX_KEYTERMS = 50

FILLERS = {'', 'hmm', 'hm', 'um', 'uh', 'ok', 'okay', 'haan', 'ha', 'हम्म', 'अं', 'हाँ', 'हां', 'हो', 'ah', 'oh',
           'नहीं', 'ना', 'yes', 'no', 'हा', 'अच्छा', 'ठीक', 'है'}


def is_filler(text: str) -> bool:
    words = [w.strip('.,!?।').casefold() for w in (text or '').split() if w.strip('.,!?।')]
    return all(w in FILLERS for w in words)


def spoken_system_prompt(lang: str) -> str:
    name = LANGUAGES.get(lang, 'Hindi')
    script = {'hi-IN': 'Devanagari', 'mr-IN': 'Devanagari', 'ta-IN': 'Tamil script', 'te-IN': 'Telugu script',
              'kn-IN': 'Kannada script', 'en-IN': 'Latin script'}.get(lang, 'Devanagari')
    return (
        'You are Anuvad, a warm, precise voice STEM tutor for Indian students. Your words are converted '
        'to speech and played aloud immediately.\n'
        f'Reply in natural spoken {name} written in {script}, the way a good Indian teacher talks. The learner '
        'code-mixes freely: keep English STEM terms (e.g. Dijkstra, eigenvalue, Kirchhoff, Big-O, priority queue) '
        'in English, in Latin script.\n'
        'Answer directly in 2 to 4 short sentences (under 60 words) unless the learner asks for detail. No '
        'greeting, do not repeat the question. First sentence must be short.\n'
        'Never output markdown, bullet points, emojis, LaTeX, code, or symbols like * # _ ^ =. Say formulas '
        'in words (e.g. "V equals I into R", "O of log n"). Say numbers naturally.\n'
        'Be correct. If verified calculation notes are given, use their result exactly. If the question is '
        'ambiguous or the transcript looks garbled, ask one short clarifying question instead of guessing.'
    )


@dataclass
class Utterance:
    no: int
    t_start: float
    segments: list[Segment] = field(default_factory=list)
    committed: bool = False
    t_end: float | None = None
    t_soft_end: float | None = None
    rejected: bool = False
    gen: 'Gen | None' = None
    prefix: str = ''
    merge_from: 'Utterance | None' = None

    def texts(self) -> list[str]:
        out = []
        if self.merge_from is not None:
            out.extend(self.merge_from.texts())
        out.extend(s.text for s in self.segments if s.text and not s.discarded)
        return out

    def finalised(self) -> bool:
        mf = self.merge_from.finalised() if self.merge_from is not None else True
        return mf and all(s.done.is_set() for s in self.segments)

    def text(self) -> str:
        parts = ([self.prefix] if self.prefix else []) + self.texts()
        return ' '.join(p.strip() for p in parts if p.strip())


@dataclass
class Gen:
    id: int
    utt: Utterance
    question: str
    lang: str
    code_mix: float
    released: asyncio.Event = field(default_factory=asyncio.Event)
    flow: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None
    cancelled: bool = False
    done_sending: bool = False
    drained: bool = False
    t_audible: float | None = None       # client-reported first audible sample (server clock)
    t_paused: float | None = None
    audio_samples_sent: int = 0
    text: str = ''
    marks: dict = field(default_factory=dict)
    llm_info: dict = field(default_factory=dict)
    preemptive: bool = False
    pending_events: list = field(default_factory=list)
    local_speech: bool = False           # browser speaks the chunks (no server audio)
    tts_name: str = ''

    def __post_init__(self):
        self.flow.set()


@dataclass
class Barge:
    gen: Gen
    t_start: float
    confirmed: bool = False
    t_confirm: float | None = None
    t_client_silence: float | None = None


class Session:
    def __init__(self, ws: WebSocket, http: aiohttp.ClientSession, settings: Settings, run_log):
        self.ws, self.http, self.s = ws, http, settings
        self.run_log = run_log
        self.send_lock = asyncio.Lock()
        self.language = 'hi-IN'
        self.topic = ''
        self.user_keyterms: list[str] | None = None
        self.endpointer = Endpointer(settings.vad)
        self.stt: SarvamSTT | WhisperSTT | None = None
        self.tts: TTSPool | EdgePool | None = None
        self.tts_mode = settings.tts_choice()          # sarvam | edge | browser (degrades in that order)
        self.tts_primary = self.tts_mode
        self.tts_degraded_at = 0.0
        self.llm = HedgedLLM(http, settings)
        self.providers: dict[str, str] = {'stt': '', 'llm': '', 'tts': ''}
        self._stt_switching = False
        self.stt_tiers = settings.stt_chain()
        self.tasks: set[asyncio.Task] = set()
        self.turn_seq = 0
        self.fence = 0
        self.gen: Gen | None = None
        self.utt: Utterance | None = None
        self.utt_seq = 0
        self.barge: Barge | None = None
        self.history: list[dict] = []
        self.closed = False
        self.counters = {'turns': 0, 'barge_cut': 0, 'barge_rejected': 0, 'false_trigger_idle': 0,
                         'preemptive_discarded': 0, 'stale_frames_blocked': 0, 'resumes': 0}
        self.last_hud = 0.0
        self.mic_frames = 0
        self.frames_since_close = 10 ** 6

    # ---------------------------------------------------------------------------- utils
    def spawn(self, coro) -> asyncio.Task:
        t = asyncio.create_task(coro)
        self.tasks.add(t)

        def done(task: asyncio.Task):
            self.tasks.discard(task)
            if not task.cancelled() and task.exception() is not None:
                log.exception('task failed', exc_info=task.exception())
                self.event('error', {'message': f'{type(task.exception()).__name__}: {task.exception()}'[:300]})
        t.add_done_callback(done)
        return t

    def event(self, kind: str, payload: dict | None = None):
        if self.closed:
            return
        msg = {'type': kind, 't_server': time.time() * 1000, **(payload or {})}
        self.spawn(self._send_text(json.dumps(msg, ensure_ascii=False)))

    async def _send_text(self, text: str):
        async with self.send_lock:
            if not self.closed:
                with contextlib.suppress(Exception):
                    await self.ws.send_text(text)

    async def _send_audio(self, turn: int, chunk: int, pcm: bytes):
        async with self.send_lock:
            if not self.closed:
                await self.ws.send_bytes(DOWN_HDR.pack(turn, chunk, 0) + pcm)

    def current_keyterms(self) -> list[str]:
        if self.user_keyterms is not None:
            return self.user_keyterms[:MAX_KEYTERMS]
        return glossary_keyterms('Auto', self.topic)[:MAX_KEYTERMS]

    # ---------------------------------------------------------------------------- life cycle
    async def run(self):
        hello = json.loads(await self.ws.receive_text())
        if hello.get('type') != 'hello':
            raise ValueError('first message must be hello')
        self.language = hello.get('language') if hello.get('language') in LANGUAGES else 'hi-IN'
        self.topic = str(hello.get('topic') or '')[:200]
        if isinstance(hello.get('keyterms'), list):
            self.user_keyterms = sanitize_terms(hello['keyterms'])
        self.client_name = str(hello.get('client') or 'browser')[:40]
        await self.open_providers()
        self.spawn(self.llm.warm())
        self.event('ready', {'language': self.language, 'keyterms': self.current_keyterms(),
                             'stt': self.providers['stt'], 'llm': self.providers['llm'], 'tts': self.providers['tts'],
                             'providers': dict(self.providers), 'gpu': whisper_device() == 'cuda',
                             'vad': {'soft_end_ms': self.s.vad.soft_end_ms, 'hard_end_ms': self.s.vad.hard_end_ms}})
        try:
            while True:
                msg = await self.ws.receive()
                if msg['type'] == 'websocket.disconnect':
                    break
                if msg.get('bytes') is not None:
                    self.on_mic(msg['bytes'])
                elif msg.get('text') is not None:
                    self.on_control(json.loads(msg['text']))
        finally:
            await self.close()

    async def close(self):
        if self.closed:
            return
        self.closed = True
        for t in list(self.tasks):
            t.cancel()
        if self.stt:
            await self.stt.close()
        if self.tts:
            await self.tts.close()

    # ---------------------------------------------------------------------------- providers
    async def open_providers(self):
        """Open STT and TTS for this session on the best configured provider; anything that
        fails at start falls back to the free local/keyless provider straight away."""
        while self.stt is None and self.stt_tiers:
            tier = self.stt_tiers[0]
            stt = self.make_stt(tier)
            try:
                await asyncio.wait_for(stt.connect(), 8)
                self.stt = stt
            except Exception as e:  # noqa: BLE001
                log.warning('STT tier %s unavailable at start: %r', tier, e)
                await stt.close()
                self.stt_tiers.pop(0)
        if self.stt is None:
            self.stt = WhisperSTT(self.s, self.language, self.current_keyterms(), self.on_stt)
            await self.stt.connect()
        self.providers['stt'] = self.stt.name
        if self.tts_mode == 'sarvam':
            self.tts = TTSPool(self.http, self.s)
            self.tts.warm(self.language)
            if self.language != 'en-IN':
                self.tts.warm('en-IN' if self.language == 'hi-IN' else 'hi-IN')
        else:
            self.tts = EdgePool(self.s)
        self.providers['tts'] = self.providers_name_for(self.tts_mode)
        ep = self.llm.primary()
        self.providers['llm'] = f'{ep.name} {ep.models[0]}' if ep else 'none configured'

    def provider_event(self, component: str, name: str, reason: str):
        self.providers[component] = name
        self.event('provider', {'component': component, 'name': name, 'reason': reason})
        self.run_log({'kind': 'provider', 'component': component, 'name': name, 'reason': reason,
                      'client': self.client_name})

    def make_stt(self, tier: str):
        if tier == 'sarvam':
            return SarvamSTT(self.http, self.s, self.language, self.current_keyterms(), self.on_stt)
        if tier == 'groq':
            return GroqWhisperSTT(self.http, self.s, self.language, self.current_keyterms(), self.on_stt)
        if tier == 'gemini':
            return GeminiSTT(self.http, self.s, self.language, self.current_keyterms(), self.on_stt)
        return WhisperSTT(self.s, self.language, self.current_keyterms(), self.on_stt)

    async def switch_stt_local(self, reason: str):
        """Live hand-over to the next STT tier (Sarvam -> Groq whisper -> local Faster-Whisper)."""
        if self._stt_switching or self.closed or len(self.stt_tiers) <= 1:
            return
        self._stt_switching = True
        try:
            self.stt_tiers.pop(0)
            new = self.make_stt(self.stt_tiers[0])
            await new.connect()
            old, self.stt = self.stt, new
            await old.close()
            self.provider_event('stt', new.name, reason)
        except Exception as e:  # noqa: BLE001
            self.event('error', {'message': f'STT fallback failed: {e!r}'[:200]})
        finally:
            self._stt_switching = False

    TTS_RETRY_AFTER = 45.0      # seconds on a fallback voice before the primary is tried again

    def maybe_restore_tts(self):
        """A transient stall must not pin the session to a fallback voice: after a cool-down the
        next turn opens on the primary again (and degrades again if it is still down)."""
        if self.tts_mode == self.tts_primary or time.time() - self.tts_degraded_at < self.TTS_RETRY_AFTER:
            return
        self.tts_mode = self.tts_primary
        if self.tts_primary == 'sarvam':
            self.tts = TTSPool(self.http, self.s)
        elif self.tts_primary == 'edge':
            self.tts = EdgePool(self.s)
        self.provider_event('tts', self.providers_name_for(self.tts_mode), 'retrying primary after cool-down')

    def providers_name_for(self, mode: str) -> str:
        return {'sarvam': f'sarvam {self.s.tts_model}', 'edge': 'edge neural (free)',
                'browser': 'browser speech (offline)'}[mode]

    def degrade_tts(self, reason: str):
        """sarvam -> edge -> browser; later turns start on the degraded provider directly."""
        self.tts_degraded_at = time.time()
        low = reason.lower()
        if self.tts_mode == self.tts_primary and any(k in low for k in ('credit', 'quota', '402', 'exhausted', '401', '403')):
            self.tts_degraded_at += 600 - self.TTS_RETRY_AFTER      # an exhausted account is not retried every turn
        if self.tts_mode == 'sarvam':
            self.tts_mode = 'edge'
            self.spawn(self.tts.close())
            self.tts = EdgePool(self.s)
            self.provider_event('tts', 'edge neural (free)', reason)
        elif self.tts_mode == 'edge':
            self.tts_mode = 'browser'
            self.provider_event('tts', 'browser speech (offline)', reason)

    # ---------------------------------------------------------------------------- uplink audio
    def tutor_audible(self) -> bool:
        g = self.gen
        if g is None or g.cancelled or not g.released.is_set() or not g.flow.is_set():
            return False
        if g.drained:
            return False
        if g.local_speech:
            return g.t_audible is not None
        if g.audio_samples_sent == 0:
            return False
        return True

    def tutor_active(self) -> bool:
        """A response exists that the learner would be interrupting (thinking or speaking)."""
        g = self.gen
        if g is None or g.cancelled or not g.released.is_set() or g.drained:
            return False
        sent = g.marks.get('first_audio_sent')
        if g.local_speech:
            if g.done_sending and sent and time.time() > sent + 25:
                g.drained = True
                return False
            return True
        if g.done_sending and sent and g.flow.is_set() and \
                time.time() > sent + g.audio_samples_sent / 16000 + 1.5:
            g.drained = True        # client never reported drain: playback must be over by now
            return False
        return True

    def on_mic(self, data: bytes):
        if len(data) <= UP_HDR.size:
            return
        _seq, ref = UP_HDR.unpack_from(data)
        pcm = data[UP_HDR.size:]
        self.mic_frames += 1
        was_open = self.stt.open is not None
        if not was_open:
            self.frames_since_close += 1
        self.endpointer.tutor_audible = self.tutor_audible()
        events = self.endpointer.feed(pcm, ref)
        if was_open:
            self.stt.push(pcm)
        for ev in events:
            getattr(self, f'on_{ev.kind}')(ev)
        b = self.barge
        if b and not b.confirmed and self.endpointer.state == 'speech' and \
                self.endpointer.speech_ms >= self.s.vad.barge_confirm_ms:
            self.confirm_barge('speech_duration')
        now = time.time()
        if now - self.last_hud > 0.1:
            self.last_hud = now
            self.event('vad_level', self.endpointer.stats())

    # ---------------------------------------------------------------------------- VAD events
    def on_start(self, ev: VADEvent):
        prev = self.utt
        self.utt_seq += 1
        utt = Utterance(self.utt_seq, ev.t)
        if prev is not None and prev.committed and prev.gen is None and not prev.rejected and not prev.finalised():
            utt.merge_from = prev          # learner kept talking before the last final arrived
        self.utt = utt
        seg = self.stt.start_segment(self.endpointer.preroll_bytes())
        utt.segments.append(seg)
        self.event('vad', {'state': 'speech_start', 't': ev.t * 1000})
        self.run_log({'kind': 'vad_start', 'tutor_audible': self.endpointer.tutor_audible,
                      'tutor_active': self.tutor_active(), 'ref': round(self.endpointer._ref, 4),
                      **self.endpointer.stats(), 'client': self.client_name})
        if self.tutor_active():
            g = self.gen
            self.barge = Barge(g, ev.t)
            g.flow.clear()
            g.t_paused = ev.t
            self.event('barge', {'phase': 'pause', 'turn': g.id, 't_start': ev.t * 1000})

    def on_resume(self, ev: VADEvent):
        utt = self.utt
        if utt is None or utt.rejected:
            self.endpointer.state = 'speech'
            return self.on_start(ev)
        self.counters['resumes'] += 1
        # only audio the previous segment did not already contain (no duplicated words)
        seg = self.stt.start_segment(self.endpointer.preroll_bytes(self.frames_since_close))
        utt.segments.append(seg)
        if utt.gen is not None and not utt.gen.released.is_set():
            self.cancel_gen(utt.gen)              # preemptive answer to a half question: drop it
            utt.gen = None
            self.counters['preemptive_discarded'] += 1
        self.event('vad', {'state': 'resume', 't': ev.t * 1000})

    def on_soft_end(self, ev: VADEvent):
        utt = self.utt
        seg = self.stt.end_segment()
        self.frames_since_close = 0
        if utt is None:
            return
        utt.t_soft_end = ev.t
        b = self.barge
        if b and not b.confirmed:
            if ev.speech_ms < self.s.vad.barge_confirm_ms:
                if seg:
                    seg.discarded = True
                utt.rejected = True
                self.reject_barge()
                return
            self.confirm_barge('soft_end')
        self.event('vad', {'state': 'soft_end', 't': ev.t * 1000})

    def on_hard_end(self, ev: VADEvent):
        utt = self.utt
        self.endpointer.learning_blocked = False
        if utt is None:
            return
        if utt.rejected:
            self.event('vad', {'state': 'speech_end', 't': ev.t * 1000, 'rejected': True})
            return
        utt.committed = True
        utt.t_end = ev.t
        self.event('vad', {'state': 'speech_end', 't': ev.t * 1000})
        if utt.gen is not None:
            self.release(utt.gen, ev.t)
        else:
            self.maybe_start(utt)

    # ---------------------------------------------------------------------------- barge-in
    def confirm_barge(self, reason: str):
        b = self.barge
        if b is None or b.confirmed:
            return
        b.confirmed = True
        b.t_confirm = time.time()
        g = b.gen
        heard = 0.0 if g.t_audible is None else max(0.0, b.t_start - g.t_audible)
        utt = self.utt
        if utt is not None and heard < 0.4 and g.utt.t_end and b.t_start - g.utt.t_end < 3.0:
            utt.prefix = g.question                       # learner was still asking: merge
        elif g.text:
            self.history.append({'role': 'user', 'content': g.question})
            self.history.append({'role': 'assistant', 'content': g.text + ' … (interrupted by the student)'})
        self.fence = g.id + 1
        self.cancel_gen(g)
        self.endpointer.learning_blocked = True
        self.counters['barge_cut'] += 1
        self.event('barge', {'phase': 'cut', 'turn': g.id, 'fence': self.fence, 'reason': reason,
                             't_start': b.t_start * 1000, 't_confirm': b.t_confirm * 1000,
                             'heard_ms': round(heard * 1000)})
        self.run_log({'kind': 'barge', 'turn': g.id, 't_start': b.t_start, 't_confirm': b.t_confirm,
                      'reason': reason, 'heard_ms': heard * 1000, 'client': self.client_name})
        self.barge = None

    def reject_barge(self):
        b = self.barge
        self.barge = None
        if b is None:
            return
        self.counters['barge_rejected'] += 1
        b.gen.flow.set()
        self.event('barge', {'phase': 'resume', 'turn': b.gen.id, 't_start': b.t_start * 1000})
        self.run_log({'kind': 'barge_rejected', 'turn': b.gen.id, 't_start': b.t_start, 'client': self.client_name})

    def cancel_gen(self, g: Gen):
        g.cancelled = True
        g.flow.set()
        g.released.set()
        if g.task and not g.task.done():
            g.task.cancel()

    # ---------------------------------------------------------------------------- STT callbacks
    def on_stt(self, kind: str, data: dict):
        if kind == 'partial':
            utt = self.utt
            if utt is None or utt.rejected:
                return
            text = ' '.join(utt.texts() + [data['text']])
            self.endpointer.hangover_ms = hangover_for(data['text'], self.s.vad)
            self.event('partial', {'text': text, 'utt': utt.no})
            b = self.barge
            if b and not b.confirmed and not is_filler(data['text']):
                self.confirm_barge('partial_transcript')
        elif kind == 'final':
            utt = self.utt
            if utt is None:
                return
            seg_ids = {s.id for s in utt.segments}
            if utt.merge_from is not None:
                seg_ids |= {s.id for s in utt.merge_from.segments}
            if data['segment'] not in seg_ids:
                return
            self.event('final_segment', {'text': data['text'], 'segment': data['segment'], 'utt': utt.no})
            if self.endpointer.state != 'speech' and self.stt.open is None:
                self.maybe_start(utt)
        elif kind == 'keyterms_ack':
            self.event('keyterms_ack', data)
        elif kind == 'stt_error':
            msg = str(data.get('message') or '').lower()
            self.event(kind, data)
            if any(k in msg for k in ('unavailable', 'credit', 'quota', 'insufficient', 'unauthor', '402', '403', 'exhausted')):
                self.spawn(self.switch_stt_local(f'cloud STT: {msg[:80]}'))
        else:
            self.event(kind, data)

    def maybe_start(self, utt: Utterance):
        if utt is not self.utt or utt.rejected or utt.gen is not None or not utt.finalised():
            return
        if self.endpointer.state == 'speech':
            return
        if utt.t_soft_end is None and not utt.committed:
            return
        text = utt.text()
        words = [w.strip('.,!?।').casefold() for w in text.replace('?', ' ').split() if w.strip('.,!?।')]
        if not words or all(w in FILLERS for w in words):
            if utt.committed:
                self.counters['false_trigger_idle'] += 1
                self.event('ignored', {'reason': 'empty_or_filler', 'text': text, 'utt': utt.no})
                self.run_log({'kind': 'ignored', 'text': text, 'client': self.client_name})
            return
        corrected, fixes = correct_technical_terms(text)
        li = detect_language(corrected, default=self.language)
        self.turn_seq = max(self.turn_seq + 1, self.fence)
        g = Gen(self.turn_seq, utt, corrected, li['lang'], li['code_mix'])
        g.preemptive = not utt.committed
        g.marks['stt_final'] = max((s.final_at or 0) for s in utt.segments) or time.time()
        g.marks['soft_end'] = utt.t_soft_end
        utt.gen = g
        self.gen = g
        self.counters['turns'] += 1
        self.event('final', {'text': corrected, 'raw': text, 'corrections': fixes, 'utt': utt.no, 'turn': g.id,
                             'lang': li['lang'], 'code_mix': li['code_mix'], 'preemptive': g.preemptive})
        g.task = self.spawn(self.run_gen(g))
        if utt.committed:
            self.release(g, utt.t_end)

    def release(self, g: Gen, t_end: float):
        g.marks['speech_end'] = t_end
        g.released.set()
        for kind, payload in g.pending_events:
            self.event(kind, payload)
        g.pending_events.clear()

    def gen_event(self, g: Gen, kind: str, payload: dict):
        if g.cancelled:
            return
        if g.released.is_set():
            self.event(kind, payload)
        else:
            g.pending_events.append((kind, payload))

    # ---------------------------------------------------------------------------- generation
    def build_messages(self, g: Gen) -> tuple[list[dict], str]:
        evidence = []
        passages = retrieve_stem_passages(g.question)
        rag = format_rag_context(passages)
        if rag:
            evidence.append(rag)
        math_check = verify_question_math(g.question)
        if math_check and math_check.get('verified'):
            evidence.append('Verified calculation (SymPy, use this exact result): '
                            f"{math_check.get('formula', math_check.get('expression', ''))} => {math_check['result']}")
        ev_text = '\n'.join(evidence)
        msgs = [{'role': 'system', 'content': spoken_system_prompt(g.lang)}]
        msgs.extend(self.history[-12:])
        if ev_text:
            msgs.append({'role': 'system', 'content': ev_text})
        msgs.append({'role': 'user', 'content': g.question})
        return msgs, ev_text

    async def run_gen(self, g: Gen):
        g.marks['gen_start'] = time.time()
        messages, evidence = self.build_messages(g)
        card_task = self.spawn(self.make_card(g, evidence))
        tts = TTSTurn(self, g)
        await tts.open()
        chunker = Chunker()
        try:
            async for delta in self.llm.stream(messages, g.llm_info):
                if 'llm_first_token' not in g.marks:
                    g.marks['llm_first_token'] = time.time()
                    self.note_llm_provider(g)
                g.text += delta
                for chunk in chunker.push(delta):
                    await tts.send(chunk)
            for chunk in chunker.flush():
                await tts.send(chunk)
            g.marks['llm_done'] = time.time()
            if not tts.chunks:
                raise RuntimeError('LLM returned no speakable text')
            await tts.finish()
            g.done_sending = True
            g.marks['audio_done'] = time.time()
            self.history.append({'role': 'user', 'content': g.question})
            self.history.append({'role': 'assistant', 'content': g.text})
            self.event('tutor', {'turn': g.id, 'text': g.text, 'final': True,
                                 'audio_ms': round(g.audio_samples_sent / 16), 'local_speech': g.local_speech})
        except asyncio.CancelledError:
            g.marks['cancelled'] = time.time()
            raise
        finally:
            await tts.close()
            if not g.cancelled:
                with contextlib.suppress(BaseException):
                    await asyncio.wait_for(card_task, 3)
            self.log_turn(g)

    def note_llm_provider(self, g: Gen):
        name = g.llm_info.get('provider')
        model = g.llm_info.get('model')
        if name and f'{name} {model}' != self.providers['llm']:
            why = g.llm_info.get('errors', ['switched'])[-1] if g.llm_info.get('fallback') else 'pinned'
            self.provider_event('llm', f'{name} {model}', str(why)[:120])

    async def _forward(self, g: Gen, chunk: int, pcm: bytes):
        await g.released.wait()
        await g.flow.wait()
        if g.cancelled or g.id < self.fence:
            self.counters['stale_frames_blocked'] += 1
            raise asyncio.CancelledError()
        if g.audio_samples_sent == 0:
            g.marks['first_audio_sent'] = time.time()
            self.event('turn_metrics', self.turn_metrics(g))
        g.audio_samples_sent += len(pcm) // 2
        await self._send_audio(g.id, chunk, pcm)

    async def make_card(self, g: Gen, evidence: str):
        try:
            raw = await asyncio.wait_for(self.llm.complete(card_messages(g.question, evidence),
                                                           role='card', max_tokens=260), 8)
        except Exception as e:  # noqa: BLE001
            g.marks['card_error'] = repr(e)[:120]
            return
        card = parse_card(raw)
        if card is None:
            return
        g.marks['card_ready'] = time.time()
        await g.released.wait()
        self.gen_event(g, 'card', {'turn': g.id, **card})

    def turn_metrics(self, g: Gen) -> dict:
        m = g.marks
        end = m.get('speech_end')

        def rel(key, base):
            v, b = m.get(key), m.get(base) if isinstance(base, str) else base
            return None if v is None or b is None else round((v - b) * 1000, 1)
        return {
            'turn': g.id, 'preemptive': g.preemptive, 'hedged': bool(g.llm_info.get('hedged')),
            'model': g.llm_info.get('model'), 'provider': g.llm_info.get('provider'), 'tts': g.tts_name,
            'tts_socket_warm': m.get('tts_socket_warm'),
            't_speech_end': end * 1000 if end else None,
            'stt_final_after_soft_end_ms': rel('stt_final', 'soft_end'),
            'stt_final_after_speech_end_ms': rel('stt_final', 'speech_end'),
            'llm_first_token_ms': rel('llm_first_token', 'gen_start'),
            'tts_first_audio_after_text_ms': rel('tts_first_audio', 'tts_first_text'),
            'server_ttfa_ms': rel('first_audio_sent', 'speech_end'),
            'lang': g.lang, 'code_mix': g.code_mix,
        }

    def log_turn(self, g: Gen):
        rec = {'kind': 'turn', 'turn': g.id, 'question': g.question, 'lang': g.lang, 'code_mix': g.code_mix,
               'answer': g.text, 'cancelled': g.cancelled, 'preemptive': g.preemptive,
               'audio_ms': g.audio_samples_sent / 16, 'marks': g.marks, 'llm': g.llm_info, 'tts': g.tts_name,
               't_audible': g.t_audible, 'client': self.client_name, 'keyterms': len(self.current_keyterms())}
        self.run_log(rec)

    # ---------------------------------------------------------------------------- control
    def on_control(self, msg: dict):
        kind = msg.get('type')
        if kind == 'ping':
            self.event('pong', {'c': msg.get('c')})
        elif kind == 'keyterms':
            terms = sanitize_terms(msg.get('terms') or [])
            self.user_keyterms = terms
            self.stt.update_keyterms(terms)
            self.event('keyterms', {'terms': terms, 'status': 'sent_to_provider'})
        elif kind == 'topic':
            self.topic = str(msg.get('topic') or '')[:200]
            extra = self.user_keyterms or []
            terms = sanitize_terms(extra + glossary_keyterms('Auto', self.topic))
            self.user_keyterms = terms
            self.stt.update_keyterms(terms)
            self.event('keyterms', {'terms': terms, 'status': 'sent_to_provider'})
        elif kind == 'playback':
            self.on_playback(msg)
        elif kind == 'reset':
            self.history.clear()

    def on_playback(self, msg: dict):
        turn = msg.get('turn')
        g = self.gen
        ev = msg.get('event')
        if ev == 'stale_dropped':
            self.counters['stale_frames_blocked'] += int(msg.get('frames') or 0)
            return
        if g is None or g.id != turn:
            if ev == 'cut_done':
                self.run_log({'kind': 'barge_client', **msg, 'client': self.client_name})
            return
        if ev == 'start':
            g.t_audible = (msg.get('t_audible_server') or 0) / 1000 or time.time()
            g.marks['audible'] = g.t_audible
            g.marks['client_ttfa_ms'] = msg.get('ttfa_ms')
            if g.local_speech and 'first_audio_sent' not in g.marks:
                g.marks['first_audio_sent'] = g.t_audible
        elif ev == 'drained':
            if g.done_sending:
                g.drained = True
                g.marks['drained'] = time.time()
        elif ev in ('cut_done', 'paused'):
            self.run_log({'kind': 'barge_client', **msg, 'client': self.client_name})



class TTSTurn:
    """Speech for one tutor turn with live provider degradation:
    Sarvam socket -> Edge neural voice -> browser speechSynthesis. A failure before any audio
    reached the learner restarts on the next provider with the same text; a failure mid-turn
    resumes from the first chunk that was not fully delivered."""

    def __init__(self, session: Session, g: Gen):
        session.maybe_restore_tts()
        self.ss, self.g = session, g
        self.sock = None
        self.pump: asyncio.Task | None = None
        self.chunks: list[str] = []
        self.delivered = 0              # index of the first chunk whose audio is not complete
        self.cur_forwarded = 0          # bytes of that chunk already forwarded
        self.local = session.tts_mode == 'browser'
        self.failed = False
        self.epoch = 0                  # bumps on every provider hand-over (stale callbacks ignore it)

    FIRST_AUDIO_DEADLINE = {'sarvam': 2.5, 'edge': 3.0}
    EDGE_FIRST_CHARS = 36          # Edge returns a clause's audio in one burst: keep the opener short

    async def open(self):
        if self.local:
            self.g.local_speech = True
            self.g.tts_name = 'browser'
            return
        try:
            self.sock, warm = await asyncio.wait_for(self.ss.tts.get(self.g.lang), 6)
            self.g.marks['tts_socket_warm'] = warm
            self.g.tts_name = self.ss.tts_mode
            self.pump = asyncio.create_task(self._pump(self.sock))
        except Exception as e:  # noqa: BLE001
            await self._degrade(f'TTS open failed: {e!r}'[:120])

    async def _pump(self, sock, offset: int = 0):
        """Forward a provider's audio as downlink frames. `offset` maps the provider's own chunk
        numbering onto this turn's chunk indices after a hand-over (the client keys the companion
        highlight on them)."""
        epoch = self.epoch
        pending = b''
        current = offset
        try:
            async for idx, pcm in sock.audio():
                idx += offset
                if 'tts_first_audio' not in self.g.marks:
                    self.g.marks['tts_first_audio'] = time.time()
                if idx != current and pending:
                    await self.ss._forward(self.g, current, pending)
                    pending = b''
                if idx != current:
                    self.delivered, self.cur_forwarded = idx, 0
                current = idx
                pending += pcm
                while len(pending) >= DOWNLINK_CHUNK * 2:
                    await self.ss._forward(self.g, current, pending[:DOWNLINK_CHUNK * 2])
                    self.cur_forwarded += DOWNLINK_CHUNK * 2
                    pending = pending[DOWNLINK_CHUNK * 2:]
            if pending:
                await self.ss._forward(self.g, current, pending)
            self.delivered, self.cur_forwarded = len(self.chunks), 0
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            self.failed = True
            self.g.marks.setdefault('tts_errors', []).append(repr(e)[:120])
            await self._degrade(f'TTS stream failed: {e!r}'[:120], epoch)

    async def send(self, chunk: str):
        if not self.chunks and not self.local and self.ss.tts_mode == 'edge' and len(chunk) > self.EDGE_FIRST_CHARS + 12:
            cut = max(chunk.rfind(' ', 0, self.EDGE_FIRST_CHARS), chunk.rfind(',', 0, self.EDGE_FIRST_CHARS))
            if cut > 12:
                await self.send(chunk[:cut + 1].strip())
                chunk = chunk[cut + 1:].strip()
        self.chunks.append(chunk)
        idx = len(self.chunks) - 1
        if idx == 0:
            self.g.marks['tts_first_text'] = time.time()
        if self.local:
            return self._speak_locally(idx)
        epoch = self.epoch
        try:
            await self.sock.send(chunk)
            if idx == 0:
                self.ss.spawn(self._watchdog(epoch))
        except Exception as e:  # noqa: BLE001
            await self._degrade(f'TTS send failed: {e!r}'[:120], epoch)
        if not self.local:
            self.ss.gen_event(self.g, 'tutor_chunk', {'turn': self.g.id, 'idx': idx, 'text': chunk})

    async def _watchdog(self, epoch: int):
        """A provider that accepts text but produces no audio in time is abandoned."""
        limit = self.FIRST_AUDIO_DEADLINE.get(self.ss.tts_mode, 3.0)
        await asyncio.sleep(limit)
        if epoch == self.epoch and not self.local and not self.g.cancelled and 'tts_first_audio' not in self.g.marks:
            await self._degrade(f'no audio within {int(limit * 1000)} ms', epoch)

    def _speak_locally(self, idx: int):
        if self.g.audio_samples_sent == 0 and 'first_audio_sent' not in self.g.marks:
            self.g.marks['first_audio_sent'] = time.time()
            self.ss.gen_event(self.g, 'turn_metrics', self.ss.turn_metrics(self.g))
        self.ss.gen_event(self.g, 'tutor_chunk', {'turn': self.g.id, 'idx': idx, 'text': self.chunks[idx],
                                                  'speak': True, 'lang': self.g.lang})

    async def _degrade(self, reason: str, epoch: int | None = None):
        """Move this turn (and the session) to the next TTS provider and resend undelivered text."""
        if self.g.cancelled or self.local or (epoch is not None and epoch != self.epoch):
            return
        self.epoch += 1
        self.g.marks.setdefault('tts_switches', []).append(reason)
        if self.pump and not self.pump.done() and self.pump is not asyncio.current_task():
            self.pump.cancel()
            with contextlib.suppress(BaseException):
                await self.pump
        if self.sock is not None:
            with contextlib.suppress(Exception):
                await self.sock.close()
        self.sock = None
        self.ss.degrade_tts(reason)
        # a clause that was cut after more than ~0.6 s of audio is not repeated on the new voice
        start = min(len(self.chunks), self.delivered + (1 if self.cur_forwarded >= 16000 * 2 * 0.6 else 0))
        self.cur_forwarded = 0
        if self.ss.tts_mode == 'edge':
            try:
                self.sock = EdgeTTSStream(self.ss.s, self.g.lang)
                self.g.tts_name = 'edge'
                self.pump = asyncio.create_task(self._pump(self.sock, start))
                epoch = self.epoch
                for text in self.chunks[start:]:
                    await self.sock.send(text)
                if self.chunks[start:]:
                    self.ss.spawn(self._watchdog(epoch))
                return
            except Exception as e:  # noqa: BLE001
                self.ss.degrade_tts(f'Edge TTS failed: {e!r}'[:120])
        # browser speech: the client synthesises the remaining chunks
        self.local = True
        self.g.local_speech = True
        self.g.tts_name = 'browser'
        for i in range(start, len(self.chunks)):
            self._speak_locally(i)

    async def finish(self):
        """All text sent: wait until every chunk's audio has been forwarded (following any
        provider hand-over that happens meanwhile)."""
        while not self.local:
            sock, pump = self.sock, self.pump
            if sock is None or pump is None:
                break
            sock.end_input()
            with contextlib.suppress(asyncio.CancelledError):
                await pump
            if self.pump is pump:
                break
        if self.failed and not self.local and self.delivered < len(self.chunks):
            raise RuntimeError('TTS failed on every provider')

    async def close(self):
        if self.pump and not self.pump.done():
            self.pump.cancel()
            with contextlib.suppress(BaseException):
                await self.pump
        if self.sock is not None:
            with contextlib.suppress(Exception):
                await self.sock.close()


def sanitize_terms(terms) -> list[str]:
    from urllib.parse import urlencode
    out: list[str] = []
    for t in terms:
        t = str(t).strip()[:64]
        if t and t not in out:
            out.append(t)
        if len(out) >= MAX_KEYTERMS:
            break
    while out and len(urlencode({'keyterms': json.dumps(out, ensure_ascii=False)})) > 7600:
        out.pop()
    return out
