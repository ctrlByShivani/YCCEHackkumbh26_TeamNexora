from __future__ import annotations

import io
import math
import wave

import numpy as np


def generate_speech_like_pcm(duration_s: float = 1.6, sample_rate: int = 16000, seed: int = 42) -> np.ndarray:
    """Create a deterministic speech-band (180-2800 Hz) modulated signal for DSP & VAD checks."""
    rng = np.random.default_rng(seed)
    n_samples = int(duration_s * sample_rate)
    t = np.linspace(0.0, duration_s, n_samples, endpoint=False)
    f0 = 155.0 + 25.0 * np.sin(2.0 * np.pi * 2.1 * t)
    carrier = (
        0.55 * np.sin(2.0 * np.pi * f0 * t)
        + 0.28 * np.sin(2.0 * np.pi * 2.2 * f0 * t)
        + 0.14 * np.sin(2.0 * np.pi * 4.5 * f0 * t)
    )
    # Syllabic amplitude envelope (~4 Hz speech cadence) with brief 0.25s silence tail
    syllable_env = 0.5 * (1.0 + np.sin(2.0 * np.pi * 3.8 * t - 0.6))
    tail_samples = int(0.35 * sample_rate)
    syllable_env[-tail_samples:] = 0.0
    jitter = rng.normal(0.0, 0.02, size=n_samples)
    sig = (carrier * syllable_env + jitter) * 0.45
    return np.clip(sig, -0.95, 0.95).astype(np.float32)


def generate_classroom_noise(n_samples: int, sample_rate: int = 16000, seed: int = 99) -> np.ndarray:
    """Synthesize stationary classroom AC/fan + distant pink-filtered babble noise."""
    rng = np.random.default_rng(seed)
    white = rng.normal(0.0, 1.0, size=n_samples).astype(np.float32)
    # Simple first-order lowpass for pink/brown classroom room-tone tilt
    b = np.zeros_like(white)
    acc = 0.0
    for i, x in enumerate(white):
        acc = 0.85 * acc + 0.15 * float(x)
        b[i] = acc
    t = np.linspace(0.0, n_samples / sample_rate, n_samples, endpoint=False)
    hvac_hum = 0.15 * np.sin(2.0 * np.pi * 100.0 * t)
    noise = b + hvac_hum.astype(np.float32)
    rms = float(np.sqrt(np.mean(noise**2))) or 1.0
    return (noise / rms).astype(np.float32)


def mix_at_snr_db(
    clean_signal: np.ndarray,
    noise_signal: np.ndarray,
    snr_db: float = 10.0,
) -> tuple[np.ndarray, float]:
    """Scale noise so exact signal-to-noise ratio equals snr_db. Returns (mixed, achieved_snr_db)."""
    sig_rms = float(np.sqrt(np.mean(clean_signal.astype(np.float64) ** 2)))
    if sig_rms <= 1e-9:
        return clean_signal.copy(), 0.0
    noise_rms = float(np.sqrt(np.mean(noise_signal.astype(np.float64) ** 2))) or 1.0
    target_noise_rms = sig_rms / (10.0 ** (snr_db / 20.0))
    scaled_noise = noise_signal * (target_noise_rms / noise_rms)
    mixed = np.clip(clean_signal + scaled_noise, -0.99, 0.99).astype(np.float32)
    achieved = 20.0 * math.log10(sig_rms / float(np.sqrt(np.mean(scaled_noise**2))))
    return mixed, round(achieved, 3)


def float32_to_pcm16_bytes(audio: np.ndarray) -> bytes:
    pcm = (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2")
    return pcm.tobytes()


def wav_bytes_to_float32(wav_bytes: bytes) -> tuple[np.ndarray, int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sr = wf.getframerate()
        frames = wf.readframes(wf.getnframes())
    samples = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    return samples, sr
