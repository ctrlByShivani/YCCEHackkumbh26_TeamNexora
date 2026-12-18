"""Early Silero VAD + endpointing state machine with noise and echo (double-talk) gating.

Events produced by `Endpointer.feed` (each carries the wall-clock detection time `t`):

  start     learner speech begins (vad.speech_start)            -> barge-in path
  soft_end  200 ms of silence: close the STT segment early
  resume    speech again after soft_end but before hard_end (same utterance)
  hard_end  hang-over elapsed: the learner's turn is over (vad.speech_end)

Gating per 32 ms window, a window counts as speech only if all of:
  * Silero probability >= start_threshold
  * window RMS exceeds the adaptive noise floor by `noise_gate_db`
  * while the tutor is audible: mic RMS > learned echo gain x playback level x margin
    (a Geigel-style double-talk detector fed by the client's playback reference)
"""
from __future__ import annotations

import importlib.resources
import math
import threading
import time
from collections import deque
from dataclasses import dataclass

import numpy as np
import onnxruntime

from .config import SAMPLE_RATE, VAD_WINDOW, VADConfig

_session_lock = threading.Lock()
_shared_session: onnxruntime.InferenceSession | None = None


def _onnx_session() -> onnxruntime.InferenceSession:
    global _shared_session
    with _session_lock:
        if _shared_session is None:
            res = importlib.resources.files('livekit.plugins.silero.resources') / 'silero_vad.onnx'
            with importlib.resources.as_file(res) as path:
                opts = onnxruntime.SessionOptions()
                opts.inter_op_num_threads = 1
                opts.intra_op_num_threads = 1
                opts.add_session_config_entry('session.intra_op.allow_spinning', '0')
                _shared_session = onnxruntime.InferenceSession(str(path), sess_options=opts,
                                                               providers=['CPUExecutionProvider'])
        return _shared_session


class SileroModel:
    """Per-stream recurrent state around the shared Silero v5 ONNX graph."""
    CONTEXT = 64

    def __init__(self):
        self._sess = _onnx_session()
        self._state = np.zeros((2, 1, 128), np.float32)
        self._context = np.zeros((1, self.CONTEXT), np.float32)
        self._sr = np.array(SAMPLE_RATE, np.int64)

    def __call__(self, window: np.ndarray) -> float:
        x = np.concatenate([self._context, window.reshape(1, -1)], axis=1)
        out, self._state = self._sess.run(None, {'input': x, 'state': self._state, 'sr': self._sr})
        self._context = x[:, -self.CONTEXT:]
        return float(out.item())


@dataclass
class VADEvent:
    kind: str
    t: float                  # wall-clock seconds (time.time()) when detected
    speech_ms: float = 0.0    # speech duration in the current utterance so far
    prob: float = 0.0


def _db(x: float) -> float:
    return 20 * math.log10(max(x, 1e-9))


class Endpointer:
    def __init__(self, cfg: VADConfig | None = None, model=None, clock=time.time):
        self.cfg = cfg or VADConfig()
        self.model = model or SileroModel()
        self.clock = clock
        self._buf = np.zeros(0, np.float32)
        self._ref = 0.0
        self.state = 'idle'          # idle | speech | soft | (after hard_end -> idle)
        self.tutor_audible = False   # set by the session while tutor audio plays
        self.hangover_ms = self.cfg.hard_end_ms
        self._run = 0                # consecutive speech windows
        self._silence_ms = 0.0
        self.speech_ms = 0.0
        self._bg: deque[float] = deque(maxlen=125)   # ~4 s of idle-window levels (dB)
        self._echo_ratios: deque[float] = deque(maxlen=60)
        self.last_prob = 0.0
        self.last_rms_db = -90.0
        self.windows = 0
        self.preroll: deque[bytes] = deque(maxlen=max(1, self.cfg.preroll_ms // 20))
        self.gated_by_echo = 0
        self.gated_by_noise = 0
        self.learning_blocked = False  # set by the session while a confirmed barge-in talks

    # -- gates -------------------------------------------------------------------
    @property
    def echo_gain(self) -> float | None:
        if len(self._echo_ratios) < 8:
            return None
        return float(np.median(self._echo_ratios))

    def _echo_ok(self, rms: float) -> bool:
        if not self.tutor_audible or self._ref < 1e-4:
            return True
        gain = self.echo_gain
        if gain is None:
            gain = 0.5   # conservative until learned: learner must be louder than the echo
        return rms > gain * self._ref * self.cfg.echo_margin

    @property
    def noise_floor_db(self) -> float:
        """Background level = median of recent idle windows, whatever Silero thinks of them:
        classroom babble is 'speech' to Silero ~97% of the time, so a prob-gated floor never adapts."""
        if len(self._bg) < 10:
            return -55.0
        return float(np.median(self._bg))

    def _update_floors(self, rms: float, prob: float, counted: bool):
        if self.state == 'idle':
            self._bg.append(_db(rms))
        if self.tutor_audible and self._ref >= 1e-4 and not self.learning_blocked:
            # every playback window except confirmed learner speech: the median stays the echo
            self._echo_ratios.append(rms / self._ref)

    # -- main entry ----------------------------------------------------------------
    def feed(self, pcm16: bytes, ref_level: float = 0.0) -> list[VADEvent]:
        """Feed one uplink frame (any length of PCM16). Returns zero or more events."""
        self._ref = max(0.0, float(ref_level))
        samples = np.frombuffer(pcm16, dtype='<i2').astype(np.float32) / 32768.0
        self._buf = np.concatenate([self._buf, samples])
        self.preroll.append(pcm16)
        events: list[VADEvent] = []
        while len(self._buf) >= VAD_WINDOW:
            window, self._buf = self._buf[:VAD_WINDOW], self._buf[VAD_WINDOW:]
            events.extend(self._window(window))
        return events

    def _window(self, window: np.ndarray) -> list[VADEvent]:
        cfg = self.cfg
        self.windows += 1
        prob = self.model(window)
        rms = float(np.sqrt(np.mean(window * window)) + 1e-12)
        self.last_prob, self.last_rms_db = prob, _db(rms)
        floor = self.noise_floor_db
        in_utt = self.state != 'idle'
        # hysteresis: starting needs a clear margin over the background, continuing a small one
        loud = _db(rms) > floor + (cfg.continue_gate_db if self.state == 'speech' else cfg.noise_gate_db)
        echo_ok = self._echo_ok(rms)
        warm = len(self._bg) >= 10      # ~320 ms of background before any turn may start
        is_speech = prob >= cfg.start_threshold and loud and echo_ok and (warm or in_utt)
        if prob >= cfg.start_threshold and not loud and not in_utt:
            self.gated_by_noise += 1
        if prob >= cfg.start_threshold and loud and not echo_ok:
            self.gated_by_echo += 1
        is_silence = prob < cfg.end_threshold or not loud or (self.tutor_audible and not echo_ok)
        self._update_floors(rms, prob, is_speech)
        win_ms = VAD_WINDOW * 1000 / 16000
        now = self.clock()
        out: list[VADEvent] = []

        if self.state == 'idle':
            self._run = self._run + 1 if is_speech else 0
            need = cfg.barge_start_windows if self.tutor_audible else cfg.start_windows
            if self._run >= need:
                self.state = 'speech'
                self.speech_ms = self._run * win_ms
                self._silence_ms = 0.0
                out.append(VADEvent('start', now, self.speech_ms, prob))
        elif self.state == 'speech':
            if is_silence:
                self._silence_ms += win_ms
                if self._silence_ms >= cfg.soft_end_ms:
                    self.state = 'soft'
                    self._run = 0
                    out.append(VADEvent('soft_end', now, self.speech_ms, prob))
            else:
                self._silence_ms = 0.0
                self.speech_ms += win_ms
        elif self.state == 'soft':
            if is_speech:
                self._run += 1
                if self._run >= cfg.start_windows:
                    self.state = 'speech'
                    self._silence_ms = 0.0
                    self.speech_ms += self._run * win_ms
                    out.append(VADEvent('resume', now, self.speech_ms, prob))
            else:
                self._run = 0
                self._silence_ms += win_ms
                if self._silence_ms >= self.hangover_ms:
                    out.append(VADEvent('hard_end', now, self.speech_ms, prob))
                    self.reset_utterance()
        return out

    def reset_utterance(self):
        self.state = 'idle'
        self._run = 0
        self._silence_ms = 0.0
        self.speech_ms = 0.0
        self.hangover_ms = self.cfg.hard_end_ms
        self.learning_blocked = False

    def preroll_bytes(self, max_frames: int | None = None) -> bytes:
        frames = list(self.preroll)
        if max_frames is not None:
            frames = frames[-max_frames:] if max_frames > 0 else []
        return b''.join(frames)

    def stats(self) -> dict:
        return {'prob': round(self.last_prob, 3), 'rms_db': round(self.last_rms_db, 1),
                'noise_floor_db': round(self.noise_floor_db, 1),
                'echo_gain': None if self.echo_gain is None else round(self.echo_gain, 4),
                'gated_echo': self.gated_by_echo, 'gated_noise': self.gated_by_noise,
                'state': self.state}


# -- adaptive hang-over from the partial transcript ------------------------------------
_CONTINUATION = {
    # Hindi / Marathi / English words that rarely end a complete question
    'और', 'तो', 'कि', 'लेकिन', 'मतलब', 'जैसे', 'यानी', 'अगर', 'क्योंकि', 'या',
    'आणि', 'म्हणजे', 'पण', 'तर', 'जर', 'कारण', 'किंवा', 'की',
    'and', 'so', 'but', 'because', 'like', 'the', 'of', 'a', 'an', 'is', 'to', 'or', 'if',
    'um', 'uh', 'umm', 'hmm', 'matlab', 'means', 'uhh', 'अं', 'हम्म',
}


def hangover_for(partial: str, cfg: VADConfig) -> int:
    text = (partial or '').strip()
    if not text:
        return cfg.hard_end_ms
    if text.endswith(('?', '？')):
        return cfg.hard_end_question_ms
    last = text.replace('-', ' ').split()[-1].strip('.,;:!।').casefold()
    if last in _CONTINUATION or text.endswith((',', '...', '…')):
        return cfg.hard_end_incomplete_ms
    return cfg.hard_end_ms
