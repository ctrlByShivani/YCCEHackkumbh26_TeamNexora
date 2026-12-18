from __future__ import annotations

import logging
import math
import tarfile
import time
import urllib.request
from pathlib import Path
from typing import cast

import numpy as np
import onnxruntime as ort
from livekit import rtc

logger = logging.getLogger("anuvad.deepfilternet")

DF_SR = 48000
DF_FFT_SIZE = 960
DF_HOP_SIZE = 480
DF_FREQ_BINS = DF_FFT_SIZE // 2 + 1  # 481
DF_NB_ERB = 32
DF_NB_DF = 96
DF_ORDER = 5
DF_LOOKAHEAD = 2
DF_NORM_ALPHA = 0.99  # round(exp(-(480/48000)/1.0), 3)
STREAM_CTX_FRAMES = 18  # 180 ms rolling context for GRU & DF taps

_DEFAULT_MODEL_DIR = (
    Path(__file__).resolve().parent.parent / "models" / "deepfilternet3" / "tmp" / "export"
)
_DF3_RELEASE_URL = (
    "https://github.com/Rikorose/DeepFilterNet/raw/main/models/DeepFilterNet3_onnx.tar.gz"
)


def ensure_deepfilternet_models(model_dir: Path | None = None) -> Path:
    """Locate or download official DeepFilterNet3 ONNX model weights."""
    base = model_dir or _DEFAULT_MODEL_DIR
    if (base / "enc.onnx").exists():
        return base
    root = Path(__file__).resolve().parent.parent / "models" / "deepfilternet3"
    existing = list(root.rglob("enc.onnx"))
    if existing:
        return existing[0].parent

    root.mkdir(parents=True, exist_ok=True)
    archive = root / "DeepFilterNet3_onnx.tar.gz"
    logger.info("Downloading official DeepFilterNet3 ONNX weights from %s", _DF3_RELEASE_URL)
    urllib.request.urlretrieve(_DF3_RELEASE_URL, archive)
    with tarfile.open(archive, "r:gz") as tf:
        tf.extractall(root, filter="data")
    archive.unlink(missing_ok=True)

    matches = list(root.rglob("enc.onnx"))
    if not matches:
        raise FileNotFoundError(f"Failed to locate enc.onnx after extracting under {root}")
    return matches[0].parent


def _freq2erb(freq_hz: float) -> float:
    return 9.265 * math.log1p(freq_hz / (24.7 * 9.265))


def _erb2freq(n_erb: float) -> float:
    return 24.7 * 9.265 * (math.exp(n_erb / 9.265) - 1.0)


def build_erb_widths(
    sr: int = DF_SR,
    fft_size: int = DF_FFT_SIZE,
    nb_bands: int = DF_NB_ERB,
    min_nb_freqs: int = 2,
) -> np.ndarray:
    """Compute exact libDF ERB bin widths summing to fft_size // 2 + 1."""
    nyq = sr / 2.0
    freq_width = sr / float(fft_size)
    erb_low = _freq2erb(0.0)
    erb_high = _freq2erb(nyq)
    step = (erb_high - erb_low) / nb_bands
    erb = np.zeros(nb_bands, dtype=np.int32)
    prev_freq = 0
    freq_over = 0
    for i in range(1, nb_bands + 1):
        f = _erb2freq(erb_low + i * step)
        fb = round(f / freq_width)
        nb_freqs = fb - prev_freq - freq_over
        if nb_freqs < min_nb_freqs:
            freq_over = min_nb_freqs - nb_freqs
            nb_freqs = min_nb_freqs
        else:
            freq_over = 0
        erb[i - 1] = nb_freqs
        prev_freq = fb
    erb[-1] += 1
    too_large = int(erb.sum()) - (fft_size // 2 + 1)
    if too_large > 0:
        erb[-1] -= too_large
    return erb


def build_vorbis_window(fft_size: int = DF_FFT_SIZE) -> np.ndarray:
    half = fft_size / 2.0
    n = np.arange(fft_size, dtype=np.float64) + 0.5
    inner = np.sin(0.5 * math.pi * n / half)
    return np.sin(0.5 * math.pi * inner * inner).astype(np.float32)


def resample_float32(samples: np.ndarray, src_sr: int, dst_sr: int) -> np.ndarray:
    """Fast deterministic rate conversion (16k <-> 48k exact 3x/1:3)."""
    if src_sr == dst_sr or len(samples) == 0:
        return samples.astype(np.float32, copy=False)
    ratio = dst_sr / float(src_sr)
    out_len = max(1, round(len(samples) * ratio))
    x_old = np.linspace(0.0, 1.0, len(samples), endpoint=False)
    x_new = np.linspace(0.0, 1.0, out_len, endpoint=False)
    return np.interp(x_new, x_old, samples).astype(np.float32)


class DeepFilterNet3Denoiser:
    """ONNXRuntime DeepFilterNet3 denoiser matching upstream libDF/DeepFilterNet3 math."""

    def __init__(self, model_dir: Path | None = None) -> None:
        base = ensure_deepfilternet_models(model_dir)

        sess_opts = ort.SessionOptions()
        sess_opts.intra_op_num_threads = 2
        sess_opts.inter_op_num_threads = 1
        providers = ["CPUExecutionProvider"]

        self.enc = ort.InferenceSession(str(base / "enc.onnx"), sess_opts, providers=providers)
        self.erb_dec = ort.InferenceSession(
            str(base / "erb_dec.onnx"), sess_opts, providers=providers
        )
        self.df_dec = ort.InferenceSession(
            str(base / "df_dec.onnx"), sess_opts, providers=providers
        )

        self.window = build_vorbis_window(DF_FFT_SIZE)
        self.wnorm = 1.0 / (DF_FFT_SIZE**2 / (2.0 * DF_HOP_SIZE))
        self.erb_widths = build_erb_widths(DF_SR, DF_FFT_SIZE, DF_NB_ERB, min_nb_freqs=2)
        self.erb_offsets = np.concatenate(([0], np.cumsum(self.erb_widths)))

        self.analysis_mem = np.zeros(DF_FFT_SIZE - DF_HOP_SIZE, dtype=np.float32)
        self.synthesis_mem = np.zeros(DF_FFT_SIZE - DF_HOP_SIZE, dtype=np.float32)
        self.mean_norm_state = np.linspace(-60.0, -90.0, DF_NB_ERB, dtype=np.float32)
        self.unit_norm_state = np.linspace(0.001, 0.0001, DF_NB_DF, dtype=np.float32)
        self._stream_specs = np.zeros((0, DF_FREQ_BINS), dtype=np.complex64)
        self._stream_erb = np.zeros((1, 1, 0, DF_NB_ERB), dtype=np.float32)
        self._stream_fspec = np.zeros((1, 2, 0, DF_NB_DF), dtype=np.float32)
        self.last_inference_ms: float = 0.0

    def reset(self) -> None:
        self.analysis_mem.fill(0.0)
        self.synthesis_mem.fill(0.0)
        self.mean_norm_state = np.linspace(-60.0, -90.0, DF_NB_ERB, dtype=np.float32)
        self.unit_norm_state = np.linspace(0.001, 0.0001, DF_NB_DF, dtype=np.float32)
        self._stream_specs = np.zeros((0, DF_FREQ_BINS), dtype=np.complex64)
        self._stream_erb = np.zeros((1, 1, 0, DF_NB_ERB), dtype=np.float32)
        self._stream_fspec = np.zeros((1, 2, 0, DF_NB_DF), dtype=np.float32)

    def _stft_frames(self, audio_48k: np.ndarray, *, stateless: bool = False) -> np.ndarray:
        n_frames = len(audio_48k) // DF_HOP_SIZE
        mem = (
            np.zeros(DF_FFT_SIZE - DF_HOP_SIZE, dtype=np.float32)
            if stateless
            else self.analysis_mem
        )
        specs = np.zeros((n_frames, DF_FREQ_BINS), dtype=np.complex64)
        for t in range(n_frames):
            hop = audio_48k[t * DF_HOP_SIZE : (t + 1) * DF_HOP_SIZE]
            buf = np.concatenate([mem, hop]) * self.window
            mem = hop.copy()
            specs[t] = (np.fft.rfft(buf) * self.wnorm).astype(np.complex64)
        if not stateless:
            self.analysis_mem = mem
        return specs

    def _istft_frames(self, specs: np.ndarray, *, stateless: bool = False) -> np.ndarray:
        n_frames = specs.shape[0]
        mem = (
            np.zeros(DF_FFT_SIZE - DF_HOP_SIZE, dtype=np.float32)
            if stateless
            else self.synthesis_mem
        )
        out = np.zeros(n_frames * DF_HOP_SIZE, dtype=np.float32)
        for t in range(n_frames):
            x = (np.fft.irfft(specs[t], n=DF_FFT_SIZE) * DF_FFT_SIZE).astype(np.float32)
            x *= self.window
            out[t * DF_HOP_SIZE : (t + 1) * DF_HOP_SIZE] = x[:DF_HOP_SIZE] + mem
            mem = x[DF_HOP_SIZE:].copy()
        if not stateless:
            self.synthesis_mem = mem
        return out

    def _extract_features(
        self, specs: np.ndarray, *, stateless: bool = False
    ) -> tuple[np.ndarray, np.ndarray]:
        t_len = specs.shape[0]
        feat_erb = np.zeros((1, 1, t_len, DF_NB_ERB), dtype=np.float32)
        feat_spec = np.zeros((1, 2, t_len, DF_NB_DF), dtype=np.float32)

        m_state = (
            np.linspace(-60.0, -90.0, DF_NB_ERB, dtype=np.float32)
            if stateless
            else self.mean_norm_state
        )
        u_state = (
            np.linspace(0.001, 0.0001, DF_NB_DF, dtype=np.float32)
            if stateless
            else self.unit_norm_state
        )

        alpha = DF_NORM_ALPHA
        for t in range(t_len):
            s = specs[t]
            mag_sq = (s.real * s.real + s.imag * s.imag).astype(np.float32)
            for b in range(DF_NB_ERB):
                lo, hi = int(self.erb_offsets[b]), int(self.erb_offsets[b + 1])
                band_pow = float(np.mean(mag_sq[lo:hi]))
                db_val = math.log10(band_pow + 1e-10) * 10.0
                m_state[b] = db_val * (1.0 - alpha) + m_state[b] * alpha
                feat_erb[0, 0, t, b] = (db_val - m_state[b]) / 40.0

            low = s[:DF_NB_DF]
            low_mag = np.abs(low)
            u_state = low_mag * (1.0 - alpha) + u_state * alpha
            denom = np.sqrt(np.maximum(u_state, 1e-12))
            feat_spec[0, 0, t, :] = low.real / denom
            feat_spec[0, 1, t, :] = low.imag / denom

        if not stateless:
            self.mean_norm_state = m_state
            self.unit_norm_state = u_state
        return feat_erb, feat_spec

    def _apply_erb_mask(self, specs: np.ndarray, mask: np.ndarray) -> np.ndarray:
        out = specs.copy()
        gains = mask[0, 0]
        for b in range(DF_NB_ERB):
            lo, hi = int(self.erb_offsets[b]), int(self.erb_offsets[b + 1])
            out[:, lo:hi] *= gains[:, b : b + 1]
        return out

    def _apply_deep_filtering(self, specs: np.ndarray, coefs: np.ndarray) -> np.ndarray:
        t_len = specs.shape[0]
        c_complex = coefs[0].reshape(t_len, DF_NB_DF, DF_ORDER, 2)
        c_vals = c_complex[..., 0] + 1j * c_complex[..., 1]

        low_spec = specs[:, :DF_NB_DF]
        padded = np.pad(low_spec, ((2, 2), (0, 0)), mode="constant")
        out_low = np.zeros((t_len, DF_NB_DF), dtype=np.complex64)
        for k in range(DF_ORDER):
            out_low += padded[k : k + t_len, :] * c_vals[:, :, k]
        return out_low

    def enhance_audio(self, audio: np.ndarray, sample_rate: int = 16000) -> np.ndarray:
        """Enhance an offline clip (float32 [-1, 1]) via DeepFilterNet3 ONNX."""
        if len(audio) == 0:
            return audio.astype(np.float32)

        t0 = time.perf_counter()
        audio_48k = resample_float32(audio.astype(np.float32), sample_rate, DF_SR)
        orig_len = len(audio_48k)
        pad_tail = DF_FFT_SIZE + ((-orig_len) % DF_HOP_SIZE)
        padded_48k = np.pad(audio_48k, (0, pad_tail), mode="constant")

        specs = self._stft_frames(padded_48k, stateless=True)
        feat_erb, feat_spec = self._extract_features(specs, stateless=True)

        if len(feat_erb[0, 0]) > DF_LOOKAHEAD:
            feat_erb_in = np.pad(
                feat_erb[:, :, DF_LOOKAHEAD:, :], ((0, 0), (0, 0), (0, DF_LOOKAHEAD), (0, 0))
            )
            feat_spec_in = np.pad(
                feat_spec[:, :, DF_LOOKAHEAD:, :], ((0, 0), (0, 0), (0, DF_LOOKAHEAD), (0, 0))
            )
        else:
            feat_erb_in, feat_spec_in = feat_erb, feat_spec

        e0, e1, e2, e3, emb, c0, _lsnr = self.enc.run(
            None, {"feat_erb": feat_erb_in, "feat_spec": feat_spec_in}
        )
        (mask,) = self.erb_dec.run(
            None, {"emb": emb, "e3": e3, "e2": e2, "e1": e1, "e0": e0}
        )
        coefs, _alpha = self.df_dec.run(None, {"emb": emb, "c0": c0})

        spec_m = self._apply_erb_mask(specs, cast(np.ndarray, mask))
        spec_e = spec_m.copy()
        spec_e[:, :DF_NB_DF] = self._apply_deep_filtering(specs, cast(np.ndarray, coefs))

        enh_48k = self._istft_frames(spec_e, stateless=True)
        delay = DF_FFT_SIZE - DF_HOP_SIZE
        aligned = enh_48k[delay : delay + orig_len]
        out = resample_float32(aligned, DF_SR, sample_rate)
        self.last_inference_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return np.clip(out, -0.99, 0.99).astype(np.float32)

    def enhance_stream_chunk(self, audio: np.ndarray, sample_rate: int = 16000) -> np.ndarray:
        """Stateful streaming enhancement for real-time 20-50ms LiveKit audio frames."""
        if len(audio) == 0:
            return audio.astype(np.float32)

        t0 = time.perf_counter()
        audio_48k = resample_float32(audio.astype(np.float32), sample_rate, DF_SR)
        rem = len(audio_48k) % DF_HOP_SIZE
        if rem:
            audio_48k = np.pad(audio_48k, (0, DF_HOP_SIZE - rem), mode="constant")

        new_specs = self._stft_frames(audio_48k, stateless=False)
        n_new = new_specs.shape[0]
        if n_new == 0:
            return audio.astype(np.float32)
        new_erb, new_fspec = self._extract_features(new_specs, stateless=False)

        self._stream_specs = np.concatenate([self._stream_specs, new_specs], axis=0)[
            -STREAM_CTX_FRAMES:
        ]
        self._stream_erb = np.concatenate([self._stream_erb, new_erb], axis=2)[
            :, :, -STREAM_CTX_FRAMES:, :
        ]
        self._stream_fspec = np.concatenate([self._stream_fspec, new_fspec], axis=2)[
            :, :, -STREAM_CTX_FRAMES:, :
        ]

        e0, e1, e2, e3, emb, c0, _lsnr = self.enc.run(
            None, {"feat_erb": self._stream_erb, "feat_spec": self._stream_fspec}
        )
        (mask,) = self.erb_dec.run(
            None, {"emb": emb, "e3": e3, "e2": e2, "e1": e1, "e0": e0}
        )
        coefs, _alpha = self.df_dec.run(None, {"emb": emb, "c0": c0})

        spec_m = self._apply_erb_mask(self._stream_specs, cast(np.ndarray, mask))
        spec_e = spec_m.copy()
        spec_e[:, :DF_NB_DF] = self._apply_deep_filtering(
            self._stream_specs, cast(np.ndarray, coefs)
        )

        enh_48k = self._istft_frames(spec_e[-n_new:], stateless=False)
        out = resample_float32(enh_48k, DF_SR, sample_rate)[: len(audio)]
        self.last_inference_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return np.clip(out, -0.99, 0.99).astype(np.float32)


class DeepFilterNetFrameProcessor(rtc.FrameProcessor[rtc.AudioFrame]):
    """LiveKit rtc.FrameProcessor running DeepFilterNet3 before Silero VAD & STT."""

    def __init__(
        self, denoiser: DeepFilterNet3Denoiser | None = None, enabled: bool = True
    ) -> None:
        self._denoiser = denoiser or DeepFilterNet3Denoiser()
        self._enabled = enabled
        self.frames_processed = 0
        self.avg_frame_ms = 0.0

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value
        if not value:
            self._denoiser.reset()

    def _process(self, frame: rtc.AudioFrame) -> rtc.AudioFrame:
        if not self._enabled or frame.samples_per_channel == 0:
            return frame
        t0 = time.perf_counter()
        pcm = np.frombuffer(frame.data, dtype="<i2")
        if frame.num_channels > 1:
            pcm = pcm.reshape(-1, frame.num_channels).mean(axis=1).astype(np.int16)
        f32 = pcm.astype(np.float32) / 32768.0
        enhanced = self._denoiser.enhance_stream_chunk(f32, sample_rate=frame.sample_rate)
        out_i16 = (np.clip(enhanced, -1.0, 1.0) * 32767.0).astype("<i2")

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.frames_processed += 1
        self.avg_frame_ms = round(
            (self.avg_frame_ms * 0.9 + elapsed_ms * 0.1)
            if self.frames_processed > 1
            else elapsed_ms,
            2,
        )
        return rtc.AudioFrame(
            data=out_i16.tobytes(),
            sample_rate=frame.sample_rate,
            num_channels=1,
            samples_per_channel=len(out_i16),
        )

    def _close(self) -> None:
        self._denoiser.reset()
