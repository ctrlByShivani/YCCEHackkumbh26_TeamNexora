from __future__ import annotations

import asyncio

import numpy as np
from livekit import rtc
from livekit.plugins import silero

from agent.deepfilternet import (
    DF_FFT_SIZE,
    DF_HOP_SIZE,
    DeepFilterNet3Denoiser,
    DeepFilterNetFrameProcessor,
)
from agent.smartboard_parser import TurnCoordinator, extract_board_events
from app.config import Settings
from eval.audio_dsp import (
    float32_to_pcm16_bytes,
    generate_classroom_noise,
    generate_speech_like_pcm,
    mix_at_snr_db,
)
from eval.datasets import STEM_STRESS_UTTERANCES, TWENTY_FIVE_STEM_KEYTERMS
from eval.suite import (
    _RUN_STORE,
    compute_term_recall,
    execute_evaluation_run,
    run_silero_vad_check,
)


def test_strip_markdown_removes_syntax_and_board_blocks() -> None:
    raw = (
        "**Newton's second law** says # force equals `dp/dt`.\n"
        "[BOARD_JSON]{\"kind\":\"formula\",\"title\":\"Force\",\"latex\":\"F=ma\"}[/BOARD_JSON]\n"
        "Samajhla ka?"
    )
    spoken, events = extract_board_events(raw, turn_id=3)
    assert "**" not in spoken
    assert "#" not in spoken
    assert "`" not in spoken
    assert "BOARD_JSON" not in spoken
    assert "Newton's second law says force equals dp/dt." in spoken
    assert len(events) == 1
    assert events[0]["kind"] == "formula"
    assert events[0]["turnId"] == 3


def test_turn_coordinator_rejects_stale_chunks_after_barge_in() -> None:
    coord = TurnCoordinator()
    t1 = coord.begin_new_turn(interrupted_active_speech=False)
    assert coord.is_turn_valid(t1) is True

    t2 = coord.begin_new_turn(interrupted_active_speech=True)
    assert t2 == t1 + 1
    assert coord.is_turn_valid(t1) is False
    assert coord.stale_chunks_rejected == 1
    assert coord.is_turn_valid(t2) is True


def test_audio_dsp_mixes_exact_10db_snr() -> None:
    clean = generate_speech_like_pcm(duration_s=1.2, sample_rate=16000, seed=101)
    noise = generate_classroom_noise(len(clean), sample_rate=16000, seed=202)
    mixed, achieved = mix_at_snr_db(clean, noise, snr_db=10.0)
    assert len(mixed) == len(clean)
    assert 9.8 <= achieved <= 10.2


def test_dataset_contains_20_utterances_and_25_terms() -> None:
    assert len(STEM_STRESS_UTTERANCES) == 20
    assert len(TWENTY_FIVE_STEM_KEYTERMS) == 25
    assert compute_term_recall("Matrix eigenvalue aur eigenvector", ("eigenvalue", "eigenvector")) == 1.0


def test_dry_run_evaluation_is_reproducible_and_honest() -> None:
    run_id = "test-dry-run"
    _RUN_STORE[run_id] = {
        "runId": run_id,
        "status": "running",
        "completed": 0,
        "total": 20,
        "summary": None,
        "error": None,
    }
    asyncio.run(
        execute_evaluation_run(
            run_id=run_id,
            settings=Settings(sarvam_api_key=""),
            seed=2026,
            snr_db=10.0,
            mode="dry-run",
            noise_cancellation="deepfilternet",
        )
    )
    job = _RUN_STORE[run_id]
    assert job["status"] == "completed"
    summary = job["summary"]
    assert summary["utteranceCount"] == 20
    assert summary["ttfaP50Ms"] is None
    assert summary["noiseAttenP50Db"] is not None
    assert summary["noiseAttenP50Db"] > 5.0
    assert "Not measured" in summary["reportMarkdown"]


def test_deepfilternet_stft_identity_and_streaming_frame_processor() -> None:
    denoiser = DeepFilterNet3Denoiser()
    t = np.linspace(0.0, 0.4, 19200, endpoint=False, dtype=np.float32)
    sig = 0.4 * np.sin(2.0 * np.pi * 440.0 * t)
    padded = np.pad(sig, (0, DF_FFT_SIZE))
    rec = denoiser._istft_frames(denoiser._stft_frames(padded, stateless=True), stateless=True)
    delay = DF_FFT_SIZE - DF_HOP_SIZE
    assert float(np.max(np.abs(rec[delay : delay + len(sig)] - sig))) < 1e-5

    proc = DeepFilterNetFrameProcessor(denoiser=denoiser, enabled=True)
    clean = np.concatenate(
        [np.zeros(8000, np.float32), generate_speech_like_pcm(0.8, 16000, 12)]
    )
    noisy, _ = mix_at_snr_db(
        clean, generate_classroom_noise(len(clean), 16000, 77), snr_db=10.0
    )
    pcm = float32_to_pcm16_bytes(noisy)
    chunks = []
    for off in range(0, len(pcm) - 1599, 1600):
        frame = rtc.AudioFrame(
            data=pcm[off : off + 1600],
            sample_rate=16000,
            num_channels=1,
            samples_per_channel=800,
        )
        out_frame = proc._process(frame)
        chunks.append(np.frombuffer(out_frame.data, dtype="<i2").astype(np.float32) / 32768.0)
    enh = np.concatenate(chunks)
    sil_in = float(np.sqrt(np.mean(noisy[:6400] ** 2)))
    sil_out = float(np.sqrt(np.mean(enh[:6400] ** 2)))
    assert sil_out < sil_in * 0.5


def test_deepfilternet_plus_silero_vad_speech_boundaries() -> None:
    denoiser = DeepFilterNet3Denoiser()
    vad = silero.VAD.load(min_speech_duration=0.06, min_silence_duration=0.25)
    clean = np.concatenate(
        [
            np.zeros(8000, np.float32),
            generate_speech_like_pcm(1.2, 16000, 31),
            np.zeros(8000, np.float32),
        ]
    )
    noisy, _ = mix_at_snr_db(
        clean, generate_classroom_noise(len(clean), 16000, 88), snr_db=10.0
    )
    denoised = denoiser.enhance_audio(noisy, sample_rate=16000)
    saw_start, saw_end, false_early = asyncio.run(run_silero_vad_check(vad, denoised, 16000))
    assert saw_start is True
    assert saw_end is True
    assert false_early == 0
