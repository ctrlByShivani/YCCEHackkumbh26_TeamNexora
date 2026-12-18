"""Ephemeral target-conditioned extraction + fail-closed active-window ECAPA verification.

Runs on the local backend CPU. No enrollment audio or profile is persisted here.
Scicom agent-10m performs causal target-speaker-conditioned extraction (Apache-2.0);
WeSpeaker ECAPA-TDNN512-LM performs independent speaker verification (CC BY 4.0) over
active speech frames only, paired with adaptive noise-floor SNR tracking and
two-stage interruption gating. VoiceLock is optional speaker filtering, NOT biometric
authentication or guaranteed speaker isolation.
"""
from __future__ import annotations

from collections import deque
import math
from pathlib import Path
import time
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field, field_validator

from speaker_model import MODEL as SPEAKER_MODEL, embed as speaker_embed, load_speaker
from voice_isolator_runtime import OnnxStream, load_model

MODEL_ID = 'scicom-agent10m-int8-e5799ee4'
MODEL = Path(__file__).parent / 'models/voice-isolator/agent-10m/int8'
FRAME_SAMPLES = 320  # 20 ms at 16 kHz


class VoiceProfile(BaseModel):
    model: Literal['scicom-agent10m-int8-e5799ee4']
    embedding: list[float] = Field(min_length=256, max_length=256, repr=False)
    speaker_embedding: list[float] = Field(min_length=192, max_length=192, repr=False)
    threshold: float = Field(ge=-0.5, le=0.99)
    calibration_min_similarity: float = Field(default=0.0, ge=-1.0, le=1.0)
    mode: Literal['balanced', 'strict'] = 'balanced'
    sensitivity: float = Field(default=0.0, ge=-0.12, le=0.12)
    session_consent: Literal[True]

    @field_validator('embedding', 'speaker_embedding')
    @classmethod
    def finite_embedding(cls, x):
        a = np.asarray(x)
        if not np.isfinite(a).all() or np.linalg.norm(a) < 1e-5:
            raise ValueError('Invalid voice vector')
        return x


def available() -> bool:
    return SPEAKER_MODEL.is_file() and all((MODEL / f).is_file() for f in ('config.json', 'enroll.onnx', 'step.onnx'))


def preload() -> None:
    if available():
        load_model(str(MODEL))
        load_speaker()


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a.ravel(), b.ravel()) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


class SpeakerFilter:
    """Call only from a single dedicated worker. 20ms input, bounded 300ms preroll.

    No automatic enrollment from the loudest speaker. No volume-only identity.
    Uses active-speech-only windows for ECAPA so gated silence never dilutes embeddings.
    """

    def __init__(self, profile: VoiceProfile):
        self.stream = OnnxStream(MODEL, live_enroll=False, max_frames=2, gate='auto')
        self.reference = np.asarray(profile.embedding, np.float32)[None]
        self.speaker = np.asarray(profile.speaker_embedding, np.float32)
        self.stream.emb = self.reference.copy()
        mode_offset = 0.06 if profile.mode == 'strict' else 0.0
        self.threshold = float(np.clip(profile.threshold + profile.sensitivity + mode_offset, 0.32, 0.85))
        self.mode = profile.mode
        self.marginal_calibration = 0.0 < profile.calibration_min_similarity < 0.55

        # Bounded buffers (never unbounded)
        self.preroll: deque[np.ndarray] = deque(maxlen=15)  # 300 ms
        self.active_raw: deque[np.ndarray] = deque(maxlen=60)  # up to 1200 ms active speech
        self.active_clean: deque[np.ndarray] = deque(maxlen=60)

        # Adaptive noise floor & SNR estimation
        self.noise_power: float | None = None
        self.estimated_snr_db: float | None = None
        self.retention_db: float | None = None

        # State machine
        self.n = 0
        self.open = False
        self.provisional_active = False
        self.candidate_run = 0
        self.quiet = 0
        self.score: float | None = None
        self.smoothed: float | None = None
        self.good = 0
        self.bad = 0
        self.last_verified = 0.0
        self.last_strong_score = 0.0
        self.accepted = 0
        self.rejected = 0
        self.rejection_run = False
        self.unclear_streak = 0
        self.recalibrate_recommended = self.marginal_calibration
        self.verify_cooldown = 0
        self.frames_since_verify = 0
        self.raw_active=False

    def _update_noise_and_snr(self, power: float, clean_power: float, gate_open: bool) -> float:
        if self.noise_power is None:
            self.noise_power = max(power, 1e-8)
        elif power < self.noise_power or (not gate_open and not self.raw_active):
            # Fast downward release, slow upward adaptation so speech never pulls floor up quickly.
            alpha = 0.15 if power < self.noise_power else 0.015
            self.noise_power = max(1e-9, (1.0 - alpha) * self.noise_power + alpha * power)
        snr_db = 10.0 * math.log10(max(power, 1e-10) / max(self.noise_power, 1e-10))
        self.estimated_snr_db = float(np.clip(snr_db, -20.0, 45.0))
        self.retention_db = float(10.0 * math.log10((clean_power + 1e-12) / (power + 1e-12)))
        return self.estimated_snr_db

    def _verify_active_window(self) -> tuple[float, float]:
        t = time.perf_counter()
        raw_clip = np.concatenate(list(self.active_raw))
        clean_clip = np.concatenate(list(self.active_clean))
        sim_raw = cosine(self.speaker, speaker_embed(raw_clip))
        sim_clean = cosine(self.speaker, speaker_embed(clean_clip)) if float(np.mean(clean_clip * clean_clip)) > 1e-6 else 0.0
        # Raw preserves speaker timbre in steady fan/room noise; extracted preserves speaker in overlap.
        score = max(sim_raw, sim_clean)
        verify_ms = (time.perf_counter() - t) * 1000.0
        return score, verify_ms

    def _apply_decision(self, score: float, final_check: bool = False) -> str | None:
        self.score = score
        self.smoothed = score if self.smoothed is None else (0.65 * score + 0.35 * self.smoothed)
        recent_continuity = (time.monotonic() - self.last_verified) < 6.0 and self.last_strong_score >= self.threshold + 0.08
        eff_th = max(0.32, self.threshold - (0.04 if recent_continuity else 0.0))

        # Short 500-750ms windows can run slightly below asymptotic score; avoid premature rejection
        # unless score is clearly impostor-like (< eff_th - 0.10) or we have >= 840ms active speech.
        sufficient_window = sum(len(frame) for frame in self.active_raw) >= 13440 or final_check
        accepted = score >= eff_th and self.smoothed >= (eff_th - 0.03)
        clearly_impostor = score < (eff_th - 0.10)

        if accepted:
            self.good += 1
            self.bad = 0
            self.last_verified = time.monotonic()
            self.last_strong_score = max(self.last_strong_score, score)
            self.unclear_streak = 0
            if not self.open:
                self.open = True
                self.provisional_active = False
                self.accepted += 1
                self.rejection_run = False
                return 'accepted'
            return None

        if clearly_impostor or sufficient_window:
            self.bad += 1
            self.good = 0
            if self.open and (self.bad >= 2 or clearly_impostor):
                self.open = False
                self.provisional_active = False
                self.unclear_streak += 1
                if self.unclear_streak >= 3:
                    self.recalibrate_recommended = True
                return 'unclear'
            if not self.open and (clearly_impostor or self.bad >= 1):
                if not self.rejection_run:
                    self.rejected += 1
                    self.rejection_run = True
                if score >= 0.28 and (self.estimated_snr_db or 0.0) >= 6.0:
                    self.unclear_streak += 1
                    if self.unclear_streak >= 3:
                        self.recalibrate_recommended = True
                self.provisional_active = False
                self.active_raw.clear()
                self.active_clean.clear()
                self.preroll.clear()
                self.verify_cooldown = 8  # 160ms before retrying if background continues
                return 'rejected'
        return None

    def push(self, pcm: bytes) -> dict:
        t0 = time.perf_counter()
        x = np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768.0
        y = self.stream.push(x)
        extract_ms = (time.perf_counter() - t0) * 1000.0

        self.n += 1
        if self.verify_cooldown > 0:
            self.verify_cooldown -= 1

        power = float(np.mean(x * x)) if len(x) else 0.0
        clean_power = float(np.mean(y * y)) if len(y) else 0.0
        gate_open = clean_power > 1e-7 and self.stream.g_since <= 5
        snr_db = self._update_noise_and_snr(power, clean_power, gate_open)

        # Candidate frame combines Scicom's target-conditioned gate with adaptive SNR awareness.
        extracted_candidate = gate_open and (clean_power > max(1e-7, (self.noise_power or 1e-8) * 0.22) or snr_db >= 3.5)
        raw_candidate=self.raw_active and power>max(1e-7,(self.noise_power or 1e-9)*1.2)
        candidate=extracted_candidate or raw_candidate
        # Balanced avoids losing the enrolled speaker when the extractor's gate
        # mistakes quiet/regionally accented speech for silence. Raw VAD is only
        # a speech signal: independent ECAPA still decides question acceptance.
        recent_strong=self.score is not None and self.score>=self.threshold+.12
        if self.mode=='balanced' and raw_candidate and (not extracted_candidate or recent_strong):
            speech_audio=x
        else:speech_audio=y

        changed: str | None = None
        verify_ms: float | None = None
        out_frames: list[np.ndarray] = []

        if candidate:
            self.quiet = 0
            self.candidate_run += 1
            self.active_raw.append(x)
            self.active_clean.append(y)
            self.frames_since_verify += 1

            # Stage 1: Fast provisional onset after 40ms of target-conditioned speech
            if not self.open and not self.provisional_active and not self.rejection_run and self.verify_cooldown == 0 and self.candidate_run >= 2:
                self.provisional_active = True
                changed = 'provisional'
                out_frames.extend(self.preroll)
                self.preroll.clear()

            # Stage 2: Verify as soon as 500ms (25 frames) of active speech exist, then every 160ms
            recent_identity=time.monotonic()-self.last_verified<8 and self.last_strong_score>=self.threshold+.10
            required_samples=6400 if recent_identity else 8000
            should_verify = (
                self.verify_cooldown == 0
                and sum(len(frame) for frame in self.active_raw) >= required_samples
                and (self.score is None or self.frames_since_verify >= 8)
            )
            if should_verify:
                self.frames_since_verify = 0
                score, verify_ms = self._verify_active_window()
                decision = self._apply_decision(score, final_check=False)
                if decision is not None:
                    changed = decision

            if self.open or self.provisional_active:
                out_frames.append(speech_audio)
            else:
                self.preroll.append(speech_audio)
                out_frames.append(np.zeros(len(y), np.float32))
        else:
            self.candidate_run = 0
            self.quiet += 1
            self.preroll.append(y)

            # Complete pending Stage 2 check on short utterances that stopped around 400-500ms
            if self.provisional_active and not self.open and self.quiet == 6:
                if sum(len(frame) for frame in self.active_raw) >= 6400:
                    score, verify_ms = self._verify_active_window()
                    changed = self._apply_decision(score, final_check=True) or 'rejected'
                elif (time.monotonic() - self.last_verified) < 3.0 and self.last_strong_score >= self.threshold + 0.10:
                    self.open = True
                    self.provisional_active = False
                    self.accepted += 1
                    changed = 'accepted'
                else:
                    self.provisional_active = False
                    self.rejected += 1
                    self.rejection_run = True
                    changed = 'rejected'
                self.active_raw.clear()
                self.active_clean.clear()

            # Pure background voice suppressed completely by Scicom gate (no candidate speech)
            if power > max(1e-6, (self.noise_power or 1e-8) * 3.0) and not candidate and self.quiet == 15 and not self.rejection_run:
                self.rejected += 1
                self.rejection_run = True
                changed = changed or 'rejected'

            if self.quiet >= 22:
                self.open = False
                self.provisional_active = False
                self.good = 0
                self.bad = 0
                self.smoothed = None
                self.score = None
                self.frames_since_verify = 0
                self.active_raw.clear()
                self.active_clean.clear()
                if self.quiet == 22:
                    changed = changed or 'silence'
                if self.quiet > 30:
                    self.preroll.clear()
                    self.rejection_run = False

            out_frames.append(np.zeros(len(y), np.float32))

        output = np.concatenate(out_frames) if len(out_frames) > 1 else out_frames[0]
        return dict(
            pcm=(np.clip(output, -1.0, 1.0) * 32767.0).astype('<i2').tobytes(),
            accepted=self.open and candidate,
            candidate=candidate,
            provisional=self.provisional_active or (candidate and time.monotonic() - self.last_verified < 2.0 and self.quiet < 8),
            transition=changed,
            similarity=self.score,
            threshold=self.threshold,
            snr_db=self.estimated_snr_db,
            retention_db=self.retention_db,
            extraction_ms=extract_ms,
            verification_ms=verify_ms,
            accepted_events=self.accepted,
            rejected_events=self.rejected,
            recalibrate_recommended=self.recalibrate_recommended,
        )

    def close(self) -> None:
        self.reference.fill(0)
        self.speaker.fill(0)
        self.stream.emb.fill(0)
        self.stream.close()
        self.preroll.clear()
        self.active_raw.clear()
        self.active_clean.clear()


def enroll(pcm: np.ndarray) -> dict:
    """8 s consented speech in RAM. Reject clipping, poor activity, unstable voices.

    Consistency is a quality screen, not guaranteed overlapping-speaker detection.
    """
    x = np.asarray(pcm, np.float32)
    if not 7 * 16000 <= len(x) <= 10 * 16000:
        raise ValueError('Speak naturally for 8 seconds.')
    chunks = [x[i:i + FRAME_SAMPLES] for i in range(0, len(x) - FRAME_SAMPLES + 1, FRAME_SAMPLES)]
    energies = np.array([float(np.mean(a * a)) for a in chunks])
    floor = float(np.percentile(energies, 10))
    active = energies > max(floor * 4.0, 1e-6)
    if float(np.mean(np.abs(x) > 0.98)) > 0.008:
        raise ValueError('Audio is clipping. Move the phone slightly away and retry.')
    if int(active.sum()) * FRAME_SAMPLES < int(3.2 * 16000):
        raise ValueError('Not enough clean speech. Use a quieter room and speak naturally.')

    active_indices = np.flatnonzero(active)
    start_sample = int(active_indices[0]) * FRAME_SAMPLES
    end_sample = min(len(x), (int(active_indices[-1]) + 1) * FRAME_SAMPLES)
    span = end_sample - start_sample
    win = min(32000, max(16000, span // 2))
    if span >= win * 2:
        offsets = [start_sample, start_sample + (span - win) // 2, end_sample - win]
    else:
        offsets = [start_sample, max(0, len(x) // 2 - 16000), max(0, len(x) - 32000)]
    segments = [x[s:s + win] for s in offsets]
    vectors = [speaker_embed(a) for a in segments]
    scores = [cosine(vectors[i], vectors[j]) for i in range(len(vectors)) for j in range(i + 1, len(vectors))]
    min_pair = min(scores)
    if min_pair < 0.45:
        raise ValueError('Voice samples are inconsistent or overlapping. Only you should speak; recalibrate in a quiet room.')
    center = np.mean(vectors, axis=0)
    center /= (np.linalg.norm(center) + 1e-12)

    # Calibrated from cross-segment genuine minimum, leaving room for short-window & room variance.
    threshold = float(np.clip(min_pair - 0.30, 0.36, 0.54))
    s = OnnxStream(MODEL, live_enroll=False, max_frames=2)
    try:
        conditioning = s.embed(x)
        s.emb = conditioning
        y = np.concatenate([s.push(a) for a in chunks])
        retention = float(np.mean(y * y) / (np.mean(x * x) + 1e-12))
        if retention < 0.35:
            raise ValueError('Excessive noise or mixed speech. Recalibrate with only your voice nearby.')
        return dict(
            model=MODEL_ID,
            embedding=conditioning.ravel().tolist(),
            speaker_embedding=center.tolist(),
            threshold=threshold,
            calibration_min_similarity=min_pair,
            calibration_status='enrollment-derived; independent impostor calibration required',
        )
    finally:
        s.close()
        x.fill(0)
