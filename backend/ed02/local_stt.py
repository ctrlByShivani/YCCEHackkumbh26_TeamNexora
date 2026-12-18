"""Local streaming STT on Faster-Whisper (free, offline; approved open stack for ED-02).

Same interface as `providers.SarvamSTT` so the session can swap providers live:
  connect / start_segment / push / end_segment / update_keyterms / close, events
  partial / final / keyterms_ack / stt_error.

Streaming: while an utterance is open the growing buffer is re-decoded every ~700 ms for
partial transcripts (greedy, no context carry-over); the final decode runs as soon as our VAD
closes the segment. Keyterms are injected through Whisper's `initial_prompt`, which biases the
decoder toward the given spellings (the free equivalent of Sarvam's `config.update`), and the
acknowledgement is immediate. A single decode lock keeps finals in segment order.
"""
from __future__ import annotations

import asyncio
import glob
import logging
import os
import site
import threading
import time
from typing import Callable

import numpy as np

from .config import SAMPLE_RATE, WHISPER_LANG, Settings
from .providers import Segment

log = logging.getLogger('ed02.local_stt')

_model = None
_model_key = None
_model_lock = threading.Lock()
_device_used = 'cpu'


def _add_cuda_dlls():
    """pip-installed NVIDIA runtime wheels (cuBLAS/cuDNN) are not on PATH on Windows. CTranslate2
    loads them with a plain LoadLibrary, which searches PATH (not the add_dll_directory list), so
    both are set."""
    dirs = []
    for base in set(site.getsitepackages() + [site.getusersitepackages(), os.path.dirname(os.path.dirname(np.__file__))]):
        for d in glob.glob(os.path.join(base, 'nvidia', '*', 'bin')):
            if d not in dirs:
                dirs.append(d)
            try:
                os.add_dll_directory(d)
            except (OSError, AttributeError):
                pass
    if dirs:
        os.environ['PATH'] = os.pathsep.join(dirs) + os.pathsep + os.environ.get('PATH', '')


def load_model(settings: Settings):
    """Load (once per process) the Faster-Whisper model on CUDA if it works, else CPU int8."""
    global _model, _model_key, _device_used
    key = (settings.whisper_model, settings.whisper_device)
    with _model_lock:
        if _model is not None and _model_key == key:
            return _model
        _add_cuda_dlls()
        from faster_whisper import WhisperModel
        devices = ['cuda', 'cpu'] if settings.whisper_device == 'auto' else [settings.whisper_device]
        last: Exception | None = None
        for dev in devices:
            try:
                t0 = time.time()
                m = WhisperModel(settings.whisper_model, device=dev,
                                 compute_type='float16' if dev == 'cuda' else 'int8',
                                 cpu_threads=max(2, (os.cpu_count() or 4) // 2))
                segs, _ = m.transcribe(np.zeros(SAMPLE_RATE, np.float32), language='hi', beam_size=1)
                list(segs)        # the generator is lazy: run it, so a broken CUDA runtime fails here
                _model, _model_key, _device_used = m, key, dev
                log.info('faster-whisper %s on %s ready in %.1fs', settings.whisper_model, dev, time.time() - t0)
                return m
            except Exception as e:  # noqa: BLE001
                last = e
                log.warning('faster-whisper on %s failed: %r', dev, e)
        raise RuntimeError(f'faster-whisper could not load: {last!r}')


def device() -> str:
    return _device_used


class WhisperSTT:
    PARTIAL_EVERY = 0.9      # seconds between partial decodes while speech continues
    MAX_PARTIAL_AUDIO = 8.0  # beyond this the partial pass is skipped: the final must not queue behind it
    MAX_WINDOW = 12.0        # seconds of audio a single decode looks at

    def __init__(self, settings: Settings, language: str, keyterms: list[str],
                 on_event: Callable[[str, dict], None]):
        self.s, self.language = settings, language
        self.keyterms = list(keyterms)
        self.on_event = on_event
        self.open: Segment | None = None
        self.awaiting: list[Segment] = []
        self.closed = False
        self.ready = asyncio.Event()
        self.config_acks = 0
        self._seq = 0
        self._buf = bytearray()
        self._decode_lock = asyncio.Lock()
        self._partial_task: asyncio.Task | None = None
        self._tasks: set[asyncio.Task] = set()
        self._model = None
        self.name = f'faster-whisper {settings.whisper_model}'

    # -- life cycle ---------------------------------------------------------------------
    async def connect(self):
        self._model = await asyncio.get_running_loop().run_in_executor(None, load_model, self.s)
        self.name = f'faster-whisper {self.s.whisper_model} ({device()})'
        self.ready.set()

    async def close(self):
        self.closed = True
        for t in list(self._tasks):
            t.cancel()
        if self._partial_task:
            self._partial_task.cancel()

    # -- utterance control ---------------------------------------------------------------
    def start_segment(self, preroll: bytes) -> Segment:
        self._seq += 1
        seg = Segment(self._seq, time.time())
        self.open = seg
        self._buf = bytearray(preroll)
        self._partial_task = self._spawn(self._partials(seg))
        return seg

    def push(self, pcm: bytes):
        if self.open is not None:
            self._buf += pcm

    def end_segment(self) -> Segment | None:
        seg, self.open = self.open, None
        if seg is None:
            return None
        seg.closed = time.time()
        if self._partial_task:
            self._partial_task.cancel()
            self._partial_task = None
        audio = self._audio(self._buf)
        self.awaiting.append(seg)
        self._spawn(self._final(seg, audio))
        return seg

    def update_keyterms(self, terms: list[str]):
        self.keyterms = list(terms)
        self.config_acks += 1
        self.on_event('keyterms_ack', {'acks': self.config_acks, 'count': len(self.keyterms)})

    # -- decoding ------------------------------------------------------------------------
    def _spawn(self, coro) -> asyncio.Task:
        t = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)
        return t

    def _audio(self, buf: bytes) -> np.ndarray:
        x = np.frombuffer(bytes(buf), '<i2').astype(np.float32) / 32768.0
        limit = int(self.MAX_WINDOW * SAMPLE_RATE)
        return x[-limit:] if len(x) > limit else x

    def _prompt(self) -> str | None:
        # Whisper conditions on this text. Written in Devanagari with the Latin terms inline it
        # keeps the model transcribing code-mixed Hindi/Marathi instead of translating noisy
        # speech into English, and it carries the exact spellings of the keyterms.
        terms = ', '.join(self.keyterms[:50]) if self.keyterms else 'matrix, algorithm, derivative'
        return ('विद्यार्थी हिंदी या मराठी में English technical terms के साथ पूछता है, जैसे: ' + terms + '.')

    def _decode(self, audio: np.ndarray, final: bool) -> str:
        if len(audio) < SAMPLE_RATE // 4:
            return ''
        # One greedy pass, no temperature fallback (a retry ladder costs seconds), and a hard
        # token budget with a repetition guard: a looping decode is the main latency killer on
        # noisy code-mixed audio with a small model.
        segs, _info = self._model.transcribe(
            audio, language=WHISPER_LANG.get(self.language, 'hi'), beam_size=1,
            best_of=1, temperature=0.0, vad_filter=False, condition_on_previous_text=False,
            initial_prompt=self._prompt(), without_timestamps=True, no_speech_threshold=0.5,
            log_prob_threshold=None, compression_ratio_threshold=None,
            max_new_tokens=int(24 + 10 * len(audio) / SAMPLE_RATE), repetition_penalty=1.15,
            no_repeat_ngram_size=3)
        return ' '.join(s.text.strip() for s in segs if s.text.strip()).strip()

    async def _partials(self, seg: Segment):
        last_len = 0
        try:
            while self.open is seg and not self.closed:
                await asyncio.sleep(self.PARTIAL_EVERY)
                if len(self._buf) - last_len < SAMPLE_RATE:      # < 0.5 s of new audio: skip
                    continue
                last_len = len(self._buf)
                audio = self._audio(self._buf)
                if len(audio) > self.MAX_PARTIAL_AUDIO * SAMPLE_RATE or self._decode_lock.locked():
                    continue
                async with self._decode_lock:
                    if self.open is not seg:
                        return
                    text = await asyncio.get_running_loop().run_in_executor(None, self._decode, audio, False)
                if text and self.open is seg and not seg.discarded:
                    seg.partial = text
                    self.on_event('partial', {'segment': seg.id, 'text': text})
        except asyncio.CancelledError:
            pass
        except Exception as e:  # noqa: BLE001
            log.warning('partial decode failed: %r', e)

    async def _final(self, seg: Segment, audio: np.ndarray):
        try:
            async with self._decode_lock:
                text = await asyncio.get_running_loop().run_in_executor(None, self._decode, audio, True)
        except Exception as e:  # noqa: BLE001
            self.on_event('stt_error', {'message': f'local STT failed: {e!r}'[:200]})
            text = ''
        if seg in self.awaiting:
            self.awaiting.remove(seg)
        if seg.done.is_set():
            return
        seg.text = text
        seg.final_at = time.time()
        seg.done.set()
        if not seg.discarded:
            self.on_event('final', {'segment': seg.id, 'text': text})


class GroqWhisperSTT(WhisperSTT):
    """Free hosted tier between Sarvam and the local model: finals come from Groq's
    `whisper-large-v3-turbo` (far more accurate than a local `small` on noisy code-mix), partials
    still from the local model so the HUD keeps its live transcript. A failed request falls back
    to the local decode for that utterance, and repeated failures tell the session to switch."""

    URL = 'https://api.groq.com/openai/v1/audio/transcriptions'
    MAX_FAILURES = 5          # consecutive failures before the session moves to the next tier
    TIMEOUT = 5.0             # a stalled request falls back to the local decode for that utterance

    def __init__(self, http, settings: Settings, language: str, keyterms: list[str],
                 on_event: Callable[[str, dict], None]):
        super().__init__(settings, language, keyterms, on_event)
        self.http = http
        self.failures = 0
        self.name = f'groq {settings.groq_stt_model}'

    async def connect(self):
        try:
            await super().connect()              # local model for partials (already preloaded)
        except Exception as e:  # noqa: BLE001
            log.warning('local partial model unavailable: %r', e)
            self._model = None
        self.name = f'groq {self.s.groq_stt_model}'
        self.ready.set()

    def _wav(self, audio: np.ndarray) -> bytes:
        import io
        import wave
        pcm = (np.clip(audio, -1, 1) * 32767).astype('<i2').tobytes()
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SAMPLE_RATE)
            w.writeframes(pcm)
        return buf.getvalue()

    async def _remote(self, audio: np.ndarray) -> str:
        import aiohttp
        form = aiohttp.FormData()
        form.add_field('file', self._wav(audio), filename='u.wav', content_type='audio/wav')
        form.add_field('model', self.s.groq_stt_model)
        form.add_field('language', WHISPER_LANG.get(self.language, 'hi'))
        form.add_field('response_format', 'json')
        form.add_field('temperature', '0')
        if self.keyterms:
            form.add_field('prompt', self._prompt())
        async with self.http.post(self.URL, data=form, headers={'Authorization': f'Bearer {self.s.groq_api_key}'},
                                  timeout=aiohttp.ClientTimeout(total=self.TIMEOUT)) as r:
            if r.status != 200:
                raise RuntimeError(f'groq stt HTTP {r.status}: {(await r.text())[:160]}')
            return str((await r.json()).get('text') or '').strip()

    async def _partials(self, seg: Segment):
        if self._model is None:
            return
        await super()._partials(seg)

    async def _final(self, seg: Segment, audio: np.ndarray):
        text = ''
        if len(audio) >= SAMPLE_RATE // 4:
            try:
                text = await self._remote(audio)
                self.failures = 0
            except Exception as e:  # noqa: BLE001
                self.failures += 1
                log.warning('groq stt failed (%d): %r', self.failures, e)
                if self._model is not None:
                    try:
                        async with self._decode_lock:
                            text = await asyncio.get_running_loop().run_in_executor(None, self._decode, audio, True)
                    except Exception as e2:  # noqa: BLE001
                        log.warning('local decode failed too: %r', e2)
                if self.failures >= self.MAX_FAILURES:
                    self.on_event('stt_error', {'message': f'STT unavailable: hosted whisper failed repeatedly ({e!r})'[:200]})
        if seg in self.awaiting:
            self.awaiting.remove(seg)
        if seg.done.is_set():
            return
        seg.text = text
        seg.final_at = time.time()
        seg.done.set()
        if not seg.discarded:
            self.on_event('final', {'segment': seg.id, 'text': text})


class GeminiSTT(GroqWhisperSTT):
    """Gemini flash-lite as a transcriber (free tier). Slower than Whisper (about 2 s) but it
    keeps code-mixed Marathi/Hindi in script and recalls the English terms well, so it sits
    between the Groq quota and the local model."""

    def __init__(self, http, settings: Settings, language: str, keyterms: list[str],
                 on_event: Callable[[str, dict], None]):
        super().__init__(http, settings, language, keyterms, on_event)
        self.name = f'gemini {settings.gemini_stt_model}'

    async def connect(self):
        await super().connect()
        self.name = f'gemini {self.s.gemini_stt_model}'

    async def _remote(self, audio: np.ndarray) -> str:
        import base64

        import aiohttp
        lang = {'hi-IN': 'Hindi', 'mr-IN': 'Marathi', 'ta-IN': 'Tamil', 'te-IN': 'Telugu',
                'kn-IN': 'Kannada', 'en-IN': 'Indian English'}.get(self.language, 'Hindi')
        terms = ', '.join(self.keyterms[:50]) if self.keyterms else 'matrix, algorithm, derivative'
        instr = (f'Transcribe this classroom audio verbatim. The student speaks {lang} (or Hindi/Marathi) '
                 f'mixed with English technical terms such as: {terms}. Write the Indian-language words in '
                 'their native script and keep the English terms in Latin script with these exact spellings. '
                 'Output only the transcript, nothing else.')
        body = {'contents': [{'parts': [{'text': instr},
                                        {'inline_data': {'mime_type': 'audio/wav',
                                                         'data': base64.b64encode(self._wav(audio)).decode()}}]}],
                'generationConfig': {'temperature': 0, 'maxOutputTokens': 200}}
        url = f'https://generativelanguage.googleapis.com/v1beta/models/{self.s.gemini_stt_model}:generateContent'
        async with self.http.post(url, json=body, headers={'x-goog-api-key': self.s.gemini_api_key},
                                  timeout=aiohttp.ClientTimeout(total=self.TIMEOUT + 2)) as r:
            if r.status != 200:
                raise RuntimeError(f'gemini stt HTTP {r.status}: {(await r.text())[:160]}')
            d = await r.json()
        try:
            return str(d['candidates'][0]['content']['parts'][0]['text']).strip()
        except (KeyError, IndexError, TypeError):
            return ''
