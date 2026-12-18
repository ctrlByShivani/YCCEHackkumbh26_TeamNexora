from __future__ import annotations

import asyncio

from agent.smartboard_parser import TurnCoordinator, extract_board_events
from app.config import Settings
from eval.audio_dsp import (
    generate_classroom_noise,
    generate_speech_like_pcm,
    mix_at_snr_db,
)
from eval.datasets import STEM_STRESS_UTTERANCES, TWENTY_FIVE_STEM_KEYTERMS
from eval.suite import _RUN_STORE, compute_term_recall, execute_evaluation_run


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
        )
    )
    job = _RUN_STORE[run_id]
    assert job["status"] == "completed"
    summary = job["summary"]
    assert summary["utteranceCount"] == 20
    assert summary["ttfaP50Ms"] is None
    assert "Not measured" in summary["reportMarkdown"]
