"""Free TTS fallback: Microsoft Edge neural voices (no key) decoded to 16 kHz PCM16.

`EdgeTTSStream` has the same shape as `providers.TTSSocket` (send / audio / end_input /
close), so the session's pump works unchanged. Chunks are synthesised concurrently and yielded
in order, so the first short clause starts playing while the next sentence is still rendering.
Latency is a few hundred ms more than a pre-warmed Sarvam socket (one HTTPS handshake per
chunk) but it keeps the tutor talking when the primary provider is down or out of credits.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import AsyncIterator

from .config import EDGE_VOICES, SAMPLE_RATE, Settings

log = logging.getLogger('ed02.tts_fallback')


def _decode_mp3(data: bytes) -> bytes:
    import miniaudio
    dec = miniaudio.decode(data, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=SAMPLE_RATE)
    return bytes(dec.samples)


class EdgeTTSStream:
    def __init__(self, settings: Settings, lang: str):
        self.s, self.lang = settings, lang
        self.voice = EDGE_VOICES.get(lang, EDGE_VOICES['hi-IN'])
        self.created = time.monotonic()
        self.sent = 0
        self.finished = 0
        self.input_done = False
        self.first_audio_at: float | None = None
        self._results: dict[int, bytes | Exception] = {}
        self._arrived = asyncio.Event()
        self._tasks: set[asyncio.Task] = set()
        self.closed = False
        self.name = f'edge {self.voice}'

    async def send(self, text: str):
        idx = self.sent
        self.sent += 1
        t = asyncio.get_running_loop().create_task(self._synth(idx, text))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    HOLD_BACK = 1152 * 3 * 2        # bytes of PCM16 held back while a chunk is still streaming
    DECODE_EVERY = 4096             # re-decode the growing MP3 after this many new bytes

    MAX_INFLIGHT = 2                # the service drops connections under bursts
    RETRIES = 2                     # ConnectionClosedBeforeAudio / timeouts are transient

    async def _synth(self, idx: int, text: str):
        """Stream one chunk: the growing MP3 is re-decoded as it arrives, so playback starts on
        the first frames instead of after the whole clause (MP3 frames decode independently;
        the last frames are held back until the stream ends). A chunk that produced no audio
        yet is retried; one that failed mid-stream is not (its text would repeat)."""
        loop = asyncio.get_running_loop()
        sem = self._sem()
        try:
            import edge_tts
            for attempt in range(self.RETRIES + 1):
                mp3 = bytearray()
                emitted = 0
                since = 0
                try:
                    async with sem:
                        async for ch in edge_tts.Communicate(text, self.voice, rate=self.s.edge_rate).stream():
                            if ch['type'] != 'audio':
                                continue
                            mp3 += ch['data']
                            since += len(ch['data'])
                            if since >= self.DECODE_EVERY:
                                since = 0
                                pcm = await loop.run_in_executor(None, _decode_mp3, bytes(mp3))
                                safe = len(pcm) - self.HOLD_BACK
                                if safe > emitted:
                                    self._push(idx, pcm[emitted:safe], False)
                                    emitted = safe
                    pcm = await loop.run_in_executor(None, _decode_mp3, bytes(mp3)) if mp3 else b''
                    self._push(idx, pcm[emitted:], True)
                    return
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001
                    if emitted or attempt == self.RETRIES:
                        raise
                    log.warning('edge-tts chunk %d attempt %d failed: %r', idx, attempt + 1, e)
                    await asyncio.sleep(0.2 * (attempt + 1))
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            self._push(idx, e, True)

    def _sem(self) -> asyncio.Semaphore:
        if getattr(self, '_inflight', None) is None:
            self._inflight = asyncio.Semaphore(self.MAX_INFLIGHT)
        return self._inflight

    def _push(self, idx: int, piece, done: bool):
        self._results.setdefault(idx, []).append((piece, done))
        self._arrived.set()

    async def audio(self) -> AsyncIterator[tuple[int, bytes]]:
        """Yield (chunk_index, pcm16) in order; ends when every sent chunk has been delivered."""
        nxt = 0
        step = SAMPLE_RATE * 2 // 10                      # 100 ms pieces, like the socket path
        carry = b''
        while True:
            pieces = self._results.get(nxt)
            if pieces:
                piece, done = pieces.pop(0)
                if isinstance(piece, Exception):
                    raise RuntimeError(f'Edge TTS failed: {piece!r}'[:200])
                if self.first_audio_at is None and piece:
                    self.first_audio_at = time.time()
                carry += piece
                while len(carry) >= step or (done and carry):
                    yield nxt, carry[:step]
                    carry = carry[step:]
                if done:
                    self._results.pop(nxt, None)
                    self.finished += 1
                    nxt += 1
                    carry = b''
                    if self.input_done and self.finished >= self.sent:
                        return
                continue
            if self.input_done and self.finished >= self.sent:
                return
            self._arrived.clear()
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._arrived.wait(), 0.25)

    def end_input(self):
        self.input_done = True

    async def close(self):
        self.closed = True
        for t in list(self._tasks):
            t.cancel()


class EdgePool:
    """Stateless stand-in for `providers.TTSPool` (no sockets to warm)."""

    def __init__(self, settings: Settings):
        self.s = settings
        self.closed = False
        self.name = 'edge-tts'

    def warm(self, lang: str):
        return None

    async def get(self, lang: str) -> tuple[EdgeTTSStream, bool]:
        return EdgeTTSStream(self.s, lang), False

    async def close(self):
        self.closed = True
