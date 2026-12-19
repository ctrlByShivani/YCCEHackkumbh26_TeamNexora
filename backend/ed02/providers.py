"""Direct streaming clients: Sarvam STT (saaras:v4 realtime) and TTS (bulbul:v4-flash), plus a
hedged streaming LLM over an ordered chain of OpenAI-compatible endpoints (Sarvam, Groq,
Gemini, local). Free/offline stand-ins live in `local_stt.py` (Faster-Whisper) and
`tts_fallback.py` (Edge neural voices); the session degrades to them live.

Written against the raw WebSocket/HTTP contracts (no framework) so every latency-relevant
step is under our control: manual endpointing driven by our own VAD, live keyterm
`config.update` with provider acknowledgement, pre-warmed TTS sockets and hedged LLM requests.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from typing import AsyncIterator, Callable
from urllib.parse import urlencode

import aiohttp

from .config import SAMPLE_RATE, TTS_SPEAKERS, LLMEndpoint, Settings

log = logging.getLogger('ed02.providers')

STT_URL = 'wss://api.sarvam.ai/speech-to-text-realtime/ws'
TTS_URL = 'wss://api.sarvam.ai/text-to-speech/ws/v2'


# =====================================================================================
# STT
# =====================================================================================
@dataclass
class Segment:
    id: int
    opened: float
    closed: float | None = None
    discarded: bool = False
    text: str = ''
    partial: str = ''
    final_at: float | None = None
    done: asyncio.Event = field(default_factory=asyncio.Event)


class SarvamSTT:
    """One persistent realtime STT socket per session, utterances delimited by our VAD."""

    def __init__(self, http: aiohttp.ClientSession, settings: Settings, language: str,
                 keyterms: list[str], on_event: Callable[[str, dict], None]):
        self.http, self.s, self.language = http, settings, language
        self.keyterms = list(keyterms)
        self.on_event = on_event
        self.ws: aiohttp.ClientWebSocketResponse | None = None
        self._out: asyncio.Queue = asyncio.Queue()
        self._tasks: list[asyncio.Task] = []
        self._seq = 0
        self.open: Segment | None = None
        self.awaiting: deque[Segment] = deque()
        self.closed = False
        self.ready = asyncio.Event()
        self.last_send = time.monotonic()
        self.config_acks = 0
        self._failures = 0
        self._connected_at = 0.0
        self.name = f'sarvam {settings.stt_model}'

    def _url(self) -> str:
        params = {'language_code': self.language, 'stream_type': self.s.stt_stream_type,
                  'endpointing': 'manual', 'encoding': 'linear16', 'sample_rate': str(SAMPLE_RATE),
                  'model': self.s.stt_model, 'mode': self.s.stt_mode, 'return_timestamps': 'false'}
        if self.keyterms:
            params['keyterms'] = json.dumps(self.keyterms, ensure_ascii=False)
        return f'{STT_URL}?{urlencode(params)}'

    async def connect(self):
        self.ws = await self.http.ws_connect(self._url(), headers={'api-subscription-key': self.s.api_key},
                                             autoping=True, heartbeat=20)
        self._connected_at = time.monotonic()
        self._tasks = [asyncio.create_task(self._writer()), asyncio.create_task(self._reader()),
                       asyncio.create_task(self._keepalive())]

    async def _writer(self):
        ws = self.ws
        while True:
            item = await self._out.get()
            if ws.closed:
                return
            if isinstance(item, bytes):
                await ws.send_bytes(item)
            else:
                await ws.send_str(json.dumps(item, ensure_ascii=False))
            self.last_send = time.monotonic()

    async def _keepalive(self):
        # Sarvam closes a realtime stream after 60 s without audio; send 100 ms of silence
        # between utterances (outside a speech_start/speech_end pair it opens no utterance).
        while True:
            await asyncio.sleep(5)
            if self.open is None and time.monotonic() - self.last_send > 25:
                self._out.put_nowait(bytes(3200))

    async def _reader(self):
        try:
            async for msg in self.ws:
                if msg.type != aiohttp.WSMsgType.TEXT:
                    break
                try:
                    data = json.loads(msg.data)
                except json.JSONDecodeError:
                    continue
                self._handle(data)
        finally:
            if not self.closed:
                self.on_event('stt_error', {'message': 'STT socket closed; reconnecting'})
                asyncio.get_running_loop().create_task(self._reconnect())

    async def _reconnect(self):
        for seg in [*self.awaiting, *([self.open] if self.open else [])]:
            self._complete(seg, '')
        self.open = None
        self.awaiting.clear()
        for t in self._tasks:
            if t is not asyncio.current_task():
                t.cancel()
        self._out = asyncio.Queue()
        # exponential back-off; a socket that dies again within 20 s counts as a failure,
        # so a provider rate limit can never turn into a tight reconnect loop
        if time.monotonic() - self._connected_at > 20:
            self._failures = 0
        self._failures += 1
        if self._failures > 3:
            self.on_event('stt_error', {'message': 'STT unavailable (provider refused repeatedly)'})
            return
        await asyncio.sleep(min(8.0, 0.5 * 2 ** (self._failures - 1)))
        if self.closed:
            return
        try:
            await self.connect()
            self.on_event('stt_reconnected', {'attempt': self._failures})
        except Exception as e:  # noqa: BLE001
            log.warning('STT reconnect failed: %r', e)
            asyncio.get_running_loop().create_task(self._reconnect())

    def _handle(self, data: dict):
        ev = data.get('event')
        if ev == 'session.begin':
            self.ready.set()
        elif ev == 'transcript.partial':
            seg = self.open or (self.awaiting[-1] if self.awaiting else None)
            text = data.get('text') or ''
            if seg is not None and not seg.discarded and text.strip():
                seg.partial = text
                self.on_event('partial', {'segment': seg.id, 'text': text})
        elif ev == 'transcript.final':
            if self.awaiting:
                seg = self.awaiting.popleft()
                self._complete(seg, data.get('text') or '')
        elif ev == 'config.updated':
            self.config_acks += 1
            self.on_event('keyterms_ack', {'acks': self.config_acks,
                                           'count': len(data.get('keyterms') or self.keyterms)})
        elif ev == 'error':
            self.on_event('stt_error', {'message': str(data.get('message') or data)[:300]})

    def _complete(self, seg: Segment, text: str):
        if seg.done.is_set():
            return
        seg.text = text.strip()
        seg.final_at = time.time()
        seg.done.set()
        if not seg.discarded:
            self.on_event('final', {'segment': seg.id, 'text': seg.text})

    # -- utterance control ---------------------------------------------------------------
    def start_segment(self, preroll: bytes) -> Segment:
        self._seq += 1
        seg = Segment(self._seq, time.time())
        self.open = seg
        self._out.put_nowait({'event': 'speech_start'})
        if preroll:
            self._out.put_nowait(preroll)
        return seg

    def push(self, pcm: bytes):
        if self.open is not None:
            self._out.put_nowait(pcm)

    def end_segment(self) -> Segment | None:
        seg, self.open = self.open, None
        if seg is None:
            return None
        seg.closed = time.time()
        self.awaiting.append(seg)
        self._out.put_nowait({'event': 'speech_end'})
        asyncio.get_running_loop().call_later(2.5, self._expire, seg)
        return seg

    def _expire(self, seg: Segment):
        # A segment of pure noise may get no final: release it instead of stalling the FIFO.
        if not seg.done.is_set():
            with contextlib.suppress(ValueError):
                self.awaiting.remove(seg)
            self._complete(seg, '')

    def update_keyterms(self, terms: list[str]):
        self.keyterms = list(terms)
        self._out.put_nowait({'event': 'config.update', 'keyterms': self.keyterms})

    async def close(self):
        self.closed = True
        with contextlib.suppress(Exception):
            if self.ws is not None and not self.ws.closed:
                await self.ws.send_str(json.dumps({'event': 'end'}))
                await self.ws.close()
        for t in self._tasks:
            t.cancel()


# =====================================================================================
# TTS
# =====================================================================================
class TTSSocket:
    def __init__(self, ws: aiohttp.ClientWebSocketResponse, lang: str):
        self.ws, self.lang = ws, lang
        self.created = time.monotonic()
        self.sent = 0
        self.finished = 0
        self.input_done = False
        self.first_audio_at: float | None = None

    async def send(self, text: str):
        self.sent += 1
        await self.ws.send_str(json.dumps({'type': 'text', 'data': {'text': text}}, ensure_ascii=False))
        await self.ws.send_str('{"type": "flush"}')

    def end_input(self):
        self.input_done = True

    async def audio(self) -> AsyncIterator[tuple[int, bytes]]:
        """Yield (chunk_index, pcm16) in order; ends when every sent chunk is final."""
        async for msg in self.ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                raise ConnectionError(f'TTS socket closed ({msg.type})')
            data = json.loads(msg.data)
            kind = data.get('type')
            if kind == 'audio':
                pcm = base64.b64decode(data['data']['audio'])
                if self.first_audio_at is None:
                    self.first_audio_at = time.time()
                yield self.finished, pcm
            elif kind == 'event' and data.get('data', {}).get('event_type') == 'final':
                self.finished += 1
                if self.input_done and self.finished >= self.sent:
                    return
            elif kind == 'error':
                raise RuntimeError(f"TTS error: {str(data.get('data'))[:300]}")

    async def close(self):
        with contextlib.suppress(Exception):
            await self.ws.close()


class TTSPool:
    """Keeps pre-connected, pre-configured TTS sockets per reply language (saves ~150-300 ms)."""

    def __init__(self, http: aiohttp.ClientSession, settings: Settings):
        self.http, self.s = http, settings
        self.name = f'sarvam {settings.tts_model}'
        self.ready: dict[str, deque[TTSSocket]] = {}
        self._filling: set[str] = set()
        self._tasks: set[asyncio.Task] = set()
        self.closed = False
        self._tasks.add(asyncio.get_event_loop().create_task(self._janitor()))

    async def _connect(self, lang: str) -> TTSSocket:
        url = f'{TTS_URL}?{urlencode({"model": self.s.tts_model, "send_completion_event": "true"})}'
        ws = await self.http.ws_connect(url, headers={'api-subscription-key': self.s.api_key}, heartbeat=20)
        cfg = {'type': 'config', 'data': {
            'target_language_code': lang, 'speaker': TTS_SPEAKERS.get(lang, TTS_SPEAKERS['hi-IN']),
            'pace': self.s.tts_pace, 'model': self.s.tts_model, 'speech_sample_rate': SAMPLE_RATE,
            'output_audio_codec': 'linear16', 'min_buffer_size': 30, 'max_chunk_length': 200}}
        await ws.send_str(json.dumps(cfg))
        return TTSSocket(ws, lang)

    def warm(self, lang: str):
        if self.closed or lang in self._filling:
            return
        q = self.ready.setdefault(lang, deque())
        if len(q) >= self.s.tts_pool_size:
            return
        self._filling.add(lang)

        async def fill():
            try:
                while len(q) < self.s.tts_pool_size and not self.closed:
                    q.append(await self._connect(lang))
            except Exception as e:  # noqa: BLE001
                log.warning('TTS warm failed: %r', e)
            finally:
                self._filling.discard(lang)
        t = asyncio.get_running_loop().create_task(fill())
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def get(self, lang: str) -> tuple[TTSSocket, bool]:
        q = self.ready.setdefault(lang, deque())
        while q:
            sock = q.popleft()
            if not sock.ws.closed and time.monotonic() - sock.created < 22:
                self.warm(lang)
                return sock, True
            await sock.close()
        sock = await self._connect(lang)
        self.warm(lang)
        return sock, False

    async def _janitor(self):
        # Sarvam closes a configured-but-idle TTS socket after ~30-40 s (measured, not the
        # documented 60 s): recycle pooled sockets older than 18 s so a warm one is always valid.
        while not self.closed:
            await asyncio.sleep(2)
            for lang, q in list(self.ready.items()):
                stale = [s for s in q if s.ws.closed or time.monotonic() - s.created > 18]
                for s in stale:
                    q.remove(s)
                    await s.close()
                if stale:
                    self.warm(lang)

    async def close(self):
        self.closed = True
        for t in list(self._tasks):
            t.cancel()
        for q in self.ready.values():
            for s in q:
                await s.close()


# =====================================================================================
# LLM: OpenAI-compatible streaming over an ordered endpoint chain
# =====================================================================================
async def _stream_once(http: aiohttp.ClientSession, s: Settings, ep: LLMEndpoint, model: str,
                       messages: list[dict], max_tokens: int, temperature: float, out: asyncio.Queue):
    body = {'model': model, 'messages': messages, 'stream': True, 'max_tokens': max_tokens,
            'temperature': temperature, **ep.extra_body}
    if ep.name != 'gemini':        # Gemini's OpenAI-compatible endpoint rejects unknown fields
        body['seed'] = s.seed
    if 'gpt-oss' in model:         # keeps the reasoning channel from eating the token budget
        body['reasoning_effort'] = 'low'
    try:
        async with http.post(ep.url, json=body, headers={**ep.headers, 'Content-Type': 'application/json'},
                             timeout=aiohttp.ClientTimeout(total=30, sock_connect=6, sock_read=12)) as r:
            if r.status != 200:
                raise RuntimeError(f'{ep.name} {model} HTTP {r.status}: {(await r.text())[:160]}')
            async for raw in r.content:
                line = raw.decode('utf-8', 'ignore').strip()
                if not line.startswith('data:'):
                    continue
                payload = line[5:].strip()
                if payload == '[DONE]':
                    break
                try:
                    delta = json.loads(payload)['choices'][0]['delta'].get('content')
                except (KeyError, IndexError, json.JSONDecodeError, TypeError):
                    continue
                if delta:
                    await out.put(('token', delta))
        await out.put(('done', None))
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001
        await out.put(('error', f'{ep.name}/{model}: {e!r}'[:200]))


class HedgedLLM:
    """Streams one completion from the first endpoint of the chain; if its first token is late a
    duplicate request races it (cuts p95). Any error moves on to the next model, then to the next
    endpoint (Sarvam -> Groq -> Gemini -> local), so a dead or exhausted provider never leaves the
    learner without an answer. `info` records which endpoint/model answered."""

    def __init__(self, http: aiohttp.ClientSession, settings: Settings):
        self.http, self.s = http, settings
        self.chain: list[LLMEndpoint] = settings.llm_endpoints()
        self.disabled: dict[str, float] = {}      # endpoint name -> monotonic time it may be retried

    def usable(self, ep: LLMEndpoint, model: str) -> bool:
        now = time.monotonic()
        return self.disabled.get(ep.name, 0) <= now and self.disabled.get(f'{ep.name}/{model}', 0) <= now

    def candidates(self) -> list[tuple[LLMEndpoint, str]]:
        out = [(ep, m) for ep in self.chain for m in ep.models if self.usable(ep, m)]
        return out or [(ep, m) for ep in self.chain for m in ep.models]

    def primary(self) -> LLMEndpoint | None:
        c = self.candidates()
        return c[0][0] if c else None

    def mark_failed(self, ep: LLMEndpoint, model: str, err: str):
        # exhausted credits / auth errors: skip this endpoint for a while instead of paying its
        # timeout on every turn; a per-model rate limit (429) only parks that model; other
        # transient errors skip the endpoint for one turn
        low = err.lower()
        if any(k in low for k in ('402', '401', '403', 'credit', 'quota', 'insufficient')):
            self.disabled[ep.name] = time.monotonic() + 600
        elif '429' in low or 'rate limit' in low:
            self.disabled[f'{ep.name}/{model}'] = time.monotonic() + 30
        else:
            self.disabled[ep.name] = time.monotonic() + 20
        log.warning('LLM endpoint %s failed: %s', ep.name, err)

    async def stream(self, messages: list[dict], info: dict, role: str = 'answer',
                     max_tokens: int | None = None, hedge: bool = True) -> AsyncIterator[str]:
        max_tokens = max_tokens or self.s.llm_max_tokens
        if role == 'card':
            cands = [(ep, m) for ep in self.chain for m in [ep.card_model] + [x for x in ep.models if x != ep.card_model]
                     if self.usable(ep, m)]
            cands = cands or [(ep, ep.card_model) for ep in self.chain]
        else:
            cands = self.candidates()
        hedge = hedge and cands[0][0].hedge       # duplicate requests would burn a free tier's rate limit
        if not cands:
            raise RuntimeError('no LLM endpoint configured (set SARVAM_API_KEY, GROQ_API_KEY, GEMINI_API_KEY or ED02_LOCAL_LLM_URL)')
        attempts: list[tuple[asyncio.Task, asyncio.Queue, LLMEndpoint, str]] = []
        next_idx = 0

        def launch(ep: LLMEndpoint, m: str):
            q: asyncio.Queue = asyncio.Queue()
            t = asyncio.create_task(_stream_once(self.http, self.s, ep, m, messages, max_tokens,
                                                 self.s.llm_temperature, q))
            attempts.append((t, q, ep, m))

        launch(*cands[0])
        next_idx = 1
        info['requested_at'] = time.time()
        winner = None
        first = None
        try:
            deadline = time.monotonic() + self.s.llm_hedge_ms / 1000
            hedged = False
            while winner is None:
                getters = {asyncio.create_task(q.get()): (t, q, ep, m) for t, q, ep, m in attempts}
                timeout = max(0.0, deadline - time.monotonic()) if hedge and not hedged and len(attempts) == 1 else None
                done, pending = await asyncio.wait(getters, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
                for g in pending:
                    g.cancel()
                if not done:
                    launch(*cands[0])                  # hedge: duplicate request on the primary
                    hedged = info['hedged'] = True
                    continue
                for g in done:
                    kind, val = g.result()
                    t, q, ep, m = getters[g]
                    if kind == 'token' and winner is None:
                        winner, first = (t, q, ep, m), val
                    elif kind in ('error', 'done') and winner is None:
                        attempts.remove((t, q, ep, m))
                        if kind == 'done':
                            val = f'{ep.name}/{m}: empty completion'
                        info.setdefault('errors', []).append(val)
                        self.mark_failed(ep, m, val)
                        if not attempts:
                            if next_idx >= len(cands):
                                raise RuntimeError(f'LLM failed on every endpoint: {info["errors"]}')
                            launch(*cands[next_idx])
                            info['fallback'] = f'{cands[next_idx][0].name}/{cands[next_idx][1]}'
                            next_idx += 1
            for item in attempts:
                if item != winner:
                    item[0].cancel()
            info['first_token_at'] = time.time()
            info['model'] = winner[3]
            info['provider'] = winner[2].name
            yield first
            _, q, _, _ = winner
            while True:
                kind, val = await q.get()
                if kind == 'token':
                    yield val
                elif kind == 'done':
                    return
                else:
                    raise RuntimeError(f'LLM stream error: {val}')
        finally:
            for t, _, _, _ in attempts:
                t.cancel()

    async def complete(self, messages: list[dict], role: str = 'card', max_tokens: int = 300) -> str:
        info: dict = {}
        parts = []
        async for d in self.stream(messages, info, role=role, max_tokens=max_tokens, hedge=False):
            parts.append(d)
        return ''.join(parts)

    async def warm(self):
        """Open the keep-alive HTTPS connection to the primary before the first question."""
        with contextlib.suppress(Exception):
            await self.complete([{'role': 'user', 'content': 'hi'}], role='answer', max_tokens=1)
