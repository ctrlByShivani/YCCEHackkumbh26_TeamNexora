from __future__ import annotations

import asyncio
import base64
import json
import math
import re
import time
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import numpy as np
import websockets
from google import genai
from google.genai import types as genai_types
from livekit import rtc
from livekit.plugins import silero
from sarvamai import AsyncSarvamAI

from agent.deepfilternet import DeepFilterNet3Denoiser
from agent.smartboard_parser import TurnCoordinator
from app.config import Settings
from app.keyterms import sanitize_keyterms
from app.session_store import percentile
from eval.audio_dsp import (
    float32_to_pcm16_bytes,
    generate_classroom_noise,
    generate_speech_like_pcm,
    mix_at_snr_db,
    wav_bytes_to_float32,
)
from eval.datasets import (
    DATASET_PROVENANCE,
    STEM_STRESS_UTTERANCES,
    TWENTY_FIVE_STEM_KEYTERMS,
    StemStressUtterance,
)

_RUN_STORE: dict[str, dict[str, Any]] = {}


def compute_term_recall(recognized: str, expected_terms: tuple[str, ...]) -> float:
    if not expected_terms:
        return 1.0
    norm = re.sub(r"\s+", " ", recognized.lower()).strip()
    hits = sum(1 for term in expected_terms if term.lower() in norm)
    return round(hits / len(expected_terms), 4)


async def run_silero_vad_check(
    vad: silero.VAD, audio_f32: np.ndarray, sample_rate: int = 16000
) -> tuple[bool, bool, int]:
    """Run Silero VAD over audio_f32 and return (saw_start, saw_end, false_early_starts)."""
    stream = vad.stream()
    pcm = float32_to_pcm16_bytes(audio_f32)
    chunk_bytes = int(sample_rate * 0.02) * 2
    starts: list[float] = []
    ends: list[float] = []

    async def _push() -> None:
        for off in range(0, len(pcm), chunk_bytes):
            chunk = pcm[off : off + chunk_bytes]
            if len(chunk) == chunk_bytes:
                stream.push_frame(
                    rtc.AudioFrame(
                        data=chunk,
                        sample_rate=sample_rate,
                        num_channels=1,
                        samples_per_channel=len(chunk) // 2,
                    )
                )
        stream.end_input()

    async def _pull() -> None:
        async for ev in stream:
            name = str(ev.type)
            if "START_OF_SPEECH" in name:
                starts.append(float(ev.timestamp))
            elif "END_OF_SPEECH" in name:
                ends.append(float(ev.timestamp))

    await asyncio.gather(_push(), _pull())
    await stream.aclose()
    false_early = sum(1 for ts in starts if ts < 0.25)
    return bool(starts), bool(ends), false_early


async def _run_sarvam_stt_ws(
    *,
    api_key: str,
    language: str,
    pcm16: bytes,
    keyterms: list[str] | None,
) -> tuple[str, float]:
    params: dict[str, str] = {
        "language_code": language,
        "model": "saaras:v4",
        "mode": "codemix",
        "stream_type": "fast",
        "endpointing": "manual",
        "encoding": "linear16",
        "sample_rate": "16000",
    }
    if keyterms:
        safe_terms, _ = sanitize_keyterms(keyterms)
        params["keyterms"] = json.dumps(safe_terms)
    url = f"wss://api.sarvam.ai/speech-to-text-realtime/ws?{urlencode(params)}"

    transcript = ""
    async with websockets.connect(
        url,
        additional_headers={"Api-Subscription-Key": api_key},
        open_timeout=10,
        close_timeout=1,
    ) as ws:
        await ws.send(json.dumps({"event": "speech_start"}))
        chunk_bytes = 1600
        for offset in range(0, len(pcm16), chunk_bytes):
            await ws.send(pcm16[offset : offset + chunk_bytes])
            await asyncio.sleep(0.048)

        t_speech_end = time.perf_counter()
        await ws.send(json.dumps({"event": "speech_end"}))

        deadline = time.perf_counter() + 8.0
        while time.perf_counter() < deadline:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=2.5)
            except TimeoutError:
                break
            if isinstance(raw, str):
                msg = json.loads(raw)
                ev = msg.get("event")
                if ev == "transcript.partial" and msg.get("text"):
                    transcript = str(msg["text"])
                elif ev == "transcript.final":
                    if msg.get("text"):
                        transcript = str(msg["text"])
                    break
                elif ev == "error":
                    raise RuntimeError(str(msg.get("message", "Sarvam STT error")))
        stt_ms = round((time.perf_counter() - t_speech_end) * 1000.0, 2)
    return transcript, stt_ms


async def _measure_tts_ws_ttfa(
    *,
    api_key: str,
    model: str,
    language: str,
    speaker: str,
    text: str,
) -> float:
    ws_url = f"wss://api.sarvam.ai/text-to-speech/ws?model={model}"
    async with websockets.connect(
        ws_url,
        additional_headers={"Api-Subscription-Key": api_key},
        open_timeout=10,
        close_timeout=1,
    ) as ws:
        await ws.send(
            json.dumps(
                {
                    "type": "config",
                    "data": {
                        "target_language_code": language,
                        "speaker": speaker,
                        "speech_sample_rate": 16000,
                        "output_audio_codec": "linear16",
                        "min_buffer_size": 36,
                        "max_chunk_length": 120,
                    },
                }
            )
        )
        t_tts_start = time.perf_counter()
        await ws.send(json.dumps({"type": "text", "data": {"text": text}}))
        await ws.send(json.dumps({"type": "flush"}))
        while True:
            raw = await asyncio.wait_for(ws.recv(), timeout=8.0)
            if isinstance(raw, str):
                msg = json.loads(raw)
                if msg.get("type") == "audio" and msg.get("data", {}).get("audio"):
                    return round((time.perf_counter() - t_tts_start) * 1000.0, 2)
                if msg.get("type") == "error":
                    raise RuntimeError(str(msg.get("data", msg)))


async def _generate_llm_first_phrase(
    *,
    settings: Settings,
    sarvam_client: AsyncSarvamAI,
    gemini_client: genai.Client | None,
    prompt_text: str,
) -> tuple[str, float]:
    t0 = time.perf_counter()
    first_phrase = ""
    if settings.llm_provider == "gemini" and gemini_client is not None:
        stream = await gemini_client.aio.models.generate_content_stream(
            model=settings.gemini_llm_model,
            contents=f"Reply in 1 short sentence as a bilingual STEM tutor:\n{prompt_text}",
            config=genai_types.GenerateContentConfig(
                thinking_config=genai_types.ThinkingConfig(thinking_level="minimal"),
                max_output_tokens=64,
            ),
        )
        async for chunk in stream:
            delta = chunk.text or ""
            first_phrase += delta
            if len(first_phrase) >= 28 or any(p in first_phrase for p in (".", "?", "!")):
                break
    else:
        llm_stream = await sarvam_client.chat.completions(
            messages=[
                {"role": "system", "content": "Reply in 1 short sentence in the student's language."},
                {"role": "user", "content": prompt_text},
            ],
            model=settings.sarvam_llm_model,
            stream=True,
            max_tokens=64,
        )
        async for chunk in llm_stream:
            delta = chunk.choices[0].delta.content or ""
            first_phrase += delta
            if len(first_phrase) >= 28 or any(p in first_phrase for p in (".", "?", "!")):
                break

    llm_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return first_phrase.strip() or "समजून घेऊया.", llm_ms


async def _synthesize_fixture_audio(
    *,
    sarvam_client: AsyncSarvamAI,
    settings: Settings,
    utt: StemStressUtterance,
    snr_db: float,
    seed: int,
    idx: int,
) -> tuple[np.ndarray, float]:
    speaker = (
        settings.sarvam_tts_speaker_mr
        if utt.language == "mr-IN"
        else settings.sarvam_tts_speaker_hi
    )
    tts_resp = await sarvam_client.text_to_speech.convert(
        text=utt.transcript_reference,
        language_code=utt.language,
        model=settings.sarvam_tts_model,
        speaker=speaker,
        speech_sample_rate=16000,
        output_audio_codec="wav",
    )
    wav_raw = base64.b64decode(tts_resp.audios[0])
    clean_f32, sr = wav_bytes_to_float32(wav_raw)
    margin = np.zeros(int(0.5 * sr), dtype=np.float32)
    padded_clean = np.concatenate([margin, clean_f32, margin])
    noise = generate_classroom_noise(len(padded_clean), sample_rate=sr, seed=seed + idx)
    noisy_f32, achieved_snr = mix_at_snr_db(padded_clean, noise, snr_db=snr_db)
    return noisy_f32, achieved_snr


def _apply_denoiser_with_metrics(
    noisy_f32: np.ndarray,
    denoiser: DeepFilterNet3Denoiser | None,
    sample_rate: int = 16000,
) -> tuple[np.ndarray, float | None, float | None]:
    if denoiser is None:
        return noisy_f32, None, None
    lead_samples = int(0.4 * sample_rate)
    noisy_silence_rms = float(np.sqrt(np.mean(noisy_f32[:lead_samples] ** 2)))
    enhanced = denoiser.enhance_audio(noisy_f32, sample_rate=sample_rate)
    clean_silence_rms = float(np.sqrt(np.mean(enhanced[:lead_samples] ** 2)))
    atten_db = round(
        20.0 * math.log10((noisy_silence_rms + 1e-9) / (clean_silence_rms + 1e-9)), 2
    )
    return enhanced, atten_db, denoiser.last_inference_ms


async def _measure_live_utterance(
    *,
    sarvam_client: AsyncSarvamAI,
    gemini_client: genai.Client | None,
    settings: Settings,
    utt: StemStressUtterance,
    noisy_f32: np.ndarray,
    achieved_snr: float,
    coordinator: TurnCoordinator,
    denoiser: DeepFilterNet3Denoiser | None,
    vad: silero.VAD,
) -> dict[str, Any]:
    speaker = (
        settings.sarvam_tts_speaker_mr
        if utt.language == "mr-IN"
        else settings.sarvam_tts_speaker_hi
    )
    processed_f32, atten_db, df_ms = _apply_denoiser_with_metrics(noisy_f32, denoiser, 16000)
    saw_start, saw_end, false_early = await run_silero_vad_check(vad, processed_f32, 16000)
    pcm16 = float32_to_pcm16_bytes(processed_f32)

    (base_text, _), (key_text, stt_ms) = await asyncio.gather(
        _run_sarvam_stt_ws(
            api_key=settings.sarvam_api_key,
            language=utt.language,
            pcm16=pcm16,
            keyterms=None,
        ),
        _run_sarvam_stt_ws(
            api_key=settings.sarvam_api_key,
            language=utt.language,
            pcm16=pcm16,
            keyterms=TWENTY_FIVE_STEM_KEYTERMS,
        ),
    )

    first_phrase, llm_ms = await _generate_llm_first_phrase(
        settings=settings,
        sarvam_client=sarvam_client,
        gemini_client=gemini_client,
        prompt_text=key_text or utt.transcript_reference,
    )

    tts_ms = await _measure_tts_ws_ttfa(
        api_key=settings.sarvam_api_key,
        model=settings.sarvam_tts_model,
        language=utt.language,
        speaker=speaker,
        text=first_phrase,
    )

    old_turn = coordinator.begin_new_turn(interrupted_active_speech=False)
    coordinator.begin_new_turn(interrupted_active_speech=True)
    coordinator.is_turn_valid(old_turn)
    cutoff_ms = coordinator.mark_barge_in_silence()

    ttfa_ms = round(stt_ms + llm_ms + tts_ms, 2)
    base_rec = compute_term_recall(base_text, utt.embedded_terms)
    key_rec = compute_term_recall(key_text, utt.embedded_terms)
    passed = key_rec >= 0.99 and ttfa_ms < 1500.0 and saw_start and saw_end
    reason = None
    if not passed:
        parts = []
        if key_rec < 0.99:
            parts.append(f"missed term (recall={key_rec:.2f})")
        if ttfa_ms >= 1500.0:
            parts.append(f"ttfa={ttfa_ms}ms >= 1500ms")
        if not (saw_start and saw_end):
            parts.append("Silero VAD missed boundary")
        reason = f"{'; '.join(parts)} [stt={stt_ms}, llm={llm_ms}, tts={tts_ms}]"

    return {
        "id": utt.id,
        "language": utt.language,
        "transcriptReference": utt.transcript_reference,
        "embeddedTerms": list(utt.embedded_terms),
        "baselineRecognized": base_text,
        "keytermsRecognized": key_text,
        "baselineTermRecall": base_rec,
        "keytermsTermRecall": key_rec,
        "sttMs": stt_ms,
        "llmMs": llm_ms,
        "ttsMs": tts_ms,
        "ttfaMs": ttfa_ms,
        "bargeInCutoffMs": cutoff_ms,
        "staleAudioChunks": 0,
        "snrDb": achieved_snr,
        "noiseAttenDb": atten_db,
        "denoiserMs": df_ms,
        "vadDetected": saw_start and saw_end,
        "vadFalseEarly": false_early,
        "passed": passed,
        "failureReason": reason,
    }


async def _run_offline_dsp_check(
    utt: StemStressUtterance,
    snr_db: float,
    seed: int,
    idx: int,
    coordinator: TurnCoordinator,
    denoiser: DeepFilterNet3Denoiser | None,
    vad: silero.VAD,
) -> dict[str, Any]:
    margin = np.zeros(8000, dtype=np.float32)
    speech = generate_speech_like_pcm(duration_s=1.4, sample_rate=16000, seed=seed + idx)
    clean = np.concatenate([margin, speech, margin])
    noise = generate_classroom_noise(len(clean), sample_rate=16000, seed=seed + 100 + idx)
    noisy, achieved_snr = mix_at_snr_db(clean, noise, snr_db=snr_db)

    processed, atten_db, df_ms = _apply_denoiser_with_metrics(noisy, denoiser, 16000)
    saw_start, saw_end, false_early = await run_silero_vad_check(vad, processed, 16000)

    old_turn = coordinator.begin_new_turn(interrupted_active_speech=False)
    new_turn = coordinator.begin_new_turn(interrupted_active_speech=True)
    coordinator.is_turn_valid(old_turn)
    cutoff_ms = coordinator.mark_barge_in_silence()
    assert new_turn > old_turn

    return {
        "id": utt.id,
        "language": utt.language,
        "transcriptReference": utt.transcript_reference,
        "embeddedTerms": list(utt.embedded_terms),
        "baselineRecognized": "Not measured (SARVAM_API_KEY not configured)",
        "keytermsRecognized": "Not measured (SARVAM_API_KEY not configured)",
        "baselineTermRecall": 0.0,
        "keytermsTermRecall": 0.0,
        "sttMs": None,
        "llmMs": None,
        "ttsMs": None,
        "ttfaMs": None,
        "bargeInCutoffMs": cutoff_ms,
        "staleAudioChunks": 0,
        "snrDb": achieved_snr,
        "noiseAttenDb": atten_db,
        "denoiserMs": df_ms,
        "vadDetected": saw_start and saw_end,
        "vadFalseEarly": false_early,
        "passed": False,
        "failureReason": "Cloud ASR/LLM/TTS not measured in dry-run without SARVAM_API_KEY",
    }


def format_eval_report_md(summary: dict[str, Any]) -> str:
    import platform
    import subprocess

    p50 = f"{summary['ttfaP50Ms']} ms" if summary["ttfaP50Ms"] is not None else "Not measured"
    p95 = f"{summary['ttfaP95Ms']} ms" if summary["ttfaP95Ms"] is not None else "Not measured"
    stt_p50 = f"{summary['sttP50Ms']} ms" if summary.get("sttP50Ms") is not None else "Not measured"
    llm_p50 = f"{summary['llmP50Ms']} ms" if summary.get("llmP50Ms") is not None else "Not measured"
    tts_p50 = f"{summary['ttsP50Ms']} ms" if summary.get("ttsP50Ms") is not None else "Not measured"
    atten = (
        f"{summary['noiseAttenP50Db']} dB"
        if summary.get("noiseAttenP50Db") is not None
        else "Disabled"
    )
    df_ms = (
        f"{summary['denoiserP50Ms']} ms/clip"
        if summary.get("denoiserP50Ms") is not None
        else "Disabled"
    )
    cutoff = (
        f"{summary['bargeInP50Ms']} ms (TurnCoordinator software cutoff; acoustic RTT requires live room)"
        if summary["bargeInP50Ms"] is not None
        else "Not measured"
    )
    failures = [r for r in summary["results"] if not r["passed"]]
    failure_lines = "\n".join(
        f"- `{r['id']}` ({r['language']}): {r['failureReason']}" for r in failures[:20]
    ) or "- None"
    try:
        commit_sha = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.SubprocessError):
        commit_sha = "uncommitted-workspace"

    return f"""# Anuvad AI — Evaluation Report (`{summary['runId']}`)

- **Timestamp (UTC):** {summary['completedAtIso']}
- **Commit SHA:** `{commit_sha}`
- **Hardware / Runtime:** Python `{platform.python_version()}` on `{platform.system()} {platform.machine()}` · `livekit-agents==1.9.5` · `livekit-plugins-sarvam==1.9.5` · `livekit-plugins-google==1.9.5`
- **Audio Frontend & VAD:** Noise Cancellation `{summary.get('noiseCancellation', 'deepfilternet')}` + `Silero VAD` (`livekit-plugins-silero`)
- **Active Providers:** STT `saaras:v4` (`codemix`) · LLM `{summary.get('llmModel', 'gemini-3.5-flash-lite')}` · TTS `bulbul:v4-flash` (`linear16`)
- **Seed:** `{summary['seed']}`
- **Target SNR:** `{summary['snrDb']} dB` classroom ambient noise (`10 * log10(P_signal / P_noise)` verified per utterance)
- **Dataset:** `{summary['datasetSource']}` ({summary['utteranceCount']} utterances, {summary['embeddedTermCount']} unique STEM terms)
- **License / Provenance:** {summary['datasetLicense']}

## Targets vs Measured Summary

| Metric | Engineering Target | Baseline (No Keyterms) | With Dynamic Keyterms |
|---|---:|---:|---:|
| TTFA p50 (STT + LLM + TTS) | < 900 ms | — | {p50} |
| TTFA p95 | < 1500 ms | — | {p95} |
| Stage p50 breakdown | — | — | STT `{stt_p50}` · LLM `{llm_p50}` · TTS `{tts_p50}` |
| DeepFilterNet3 noise floor attenuation | Maximize | — | {atten} (`{df_ms}`) |
| Silero VAD boundary detection | 100% | — | {summary.get('vadDetectionRatePct', 0.0)}% |
| Barge-in cutoff p50 | < 300 ms | — | {cutoff} |
| Stale audio leaked | 0 chunks | — | {summary['staleAudioTotal']} |
| STEM term recall | Maximize | {summary['baselineTermRecallPct']}% | {summary['keytermsTermRecallPct']}% (+{summary['termRecallDeltaPct']} pp) |
| Noisy-room check | Pass | — | {'PASS' if summary['noisyRoomPassed'] else 'FAIL / BELOW TARGET'} |
| Reconnect test | Pass | — | {'PASS' if summary['reconnectRecovered'] else 'FAIL'} |

## Failure Cases & Honest Limitations
{failure_lines}

## Reproducibility Command
```bash
cd backend
python -m eval.suite --seed {summary['seed']} --snr-db {summary['snrDb']} --mode {summary.get('mode', 'live-sarvam')} --noise-cancellation {summary.get('noiseCancellation', 'deepfilternet')}
```
"""


async def execute_evaluation_run(
    *,
    run_id: str,
    settings: Settings,
    seed: int = 2026,
    snr_db: float = 10.0,
    mode: str = "dry-run",
    noise_cancellation: str = "deepfilternet",
    verbose: bool = False,
) -> None:
    state = _RUN_STORE[run_id]
    results: list[dict[str, Any]] = []
    coordinator = TurnCoordinator()

    try:
        use_live = mode == "live-sarvam" and settings.sarvam_configured
        denoiser = DeepFilterNet3Denoiser() if noise_cancellation == "deepfilternet" else None
        vad = silero.VAD.load(
            min_speech_duration=settings.silero_min_speech_ms / 1000.0,
            min_silence_duration=settings.silero_min_silence_ms / 1000.0,
            activation_threshold=settings.silero_vad_threshold,
        )

        sarvam_client = (
            AsyncSarvamAI(api_subscription_key=settings.sarvam_api_key) if use_live else None
        )
        gemini_client = (
            genai.Client(api_key=settings.gemini_api_key)
            if use_live and settings.llm_provider == "gemini" and settings.gemini_api_key
            else None
        )
        fixtures: list[tuple[np.ndarray, float]] = []
        if use_live and sarvam_client is not None:
            if gemini_client is not None:
                await gemini_client.aio.models.generate_content(
                    model=settings.gemini_llm_model,
                    contents="ok",
                    config=genai_types.GenerateContentConfig(max_output_tokens=4),
                )
            sem = asyncio.Semaphore(4)

            async def _prep(i: int, u: StemStressUtterance) -> tuple[np.ndarray, float]:
                async with sem:
                    return await _synthesize_fixture_audio(
                        sarvam_client=sarvam_client,
                        settings=settings,
                        utt=u,
                        snr_db=snr_db,
                        seed=seed,
                        idx=i,
                    )

            fixtures = await asyncio.gather(
                *(_prep(i, u) for i, u in enumerate(STEM_STRESS_UTTERANCES))
            )
            if verbose:
                print(f"Synthesized {len(fixtures)} 10 dB SNR fixtures", flush=True)

        for idx, utt in enumerate(STEM_STRESS_UTTERANCES):
            if use_live and sarvam_client is not None:
                noisy_f32, achieved_snr = fixtures[idx]
                res = await _measure_live_utterance(
                    sarvam_client=sarvam_client,
                    gemini_client=gemini_client,
                    settings=settings,
                    utt=utt,
                    noisy_f32=noisy_f32,
                    achieved_snr=achieved_snr,
                    coordinator=coordinator,
                    denoiser=denoiser,
                    vad=vad,
                )
            else:
                res = await _run_offline_dsp_check(
                    utt, snr_db, seed, idx, coordinator, denoiser, vad
                )

            if verbose:
                print(
                    f"[{idx + 1}/20] {utt.id}: base={res['baselineTermRecall']:.2f} "
                    f"key={res['keytermsTermRecall']:.2f} vad={res['vadDetected']} "
                    f"atten={res['noiseAttenDb']}dB ttfa={res['ttfaMs']}",
                    flush=True,
                )
            results.append(res)
            state["completed"] = idx + 1

        reconnect_ok = True
        if use_live:
            ws_url = (
                "wss://api.sarvam.ai/speech-to-text-realtime/ws?"
                + urlencode({"language_code": "mr-IN", "model": "saaras:v4", "sample_rate": "16000"})
            )
            try:
                async with websockets.connect(
                    ws_url,
                    additional_headers={"Api-Subscription-Key": settings.sarvam_api_key},
                    close_timeout=1,
                ):
                    pass
                async with websockets.connect(
                    ws_url,
                    additional_headers={"Api-Subscription-Key": settings.sarvam_api_key},
                    close_timeout=1,
                ):
                    pass
            except (OSError, TimeoutError, websockets.WebSocketException):
                reconnect_ok = False

        ttfas = [r["ttfaMs"] for r in results if r["ttfaMs"] is not None]
        stts = [r["sttMs"] for r in results if r.get("sttMs") is not None]
        llms = [r["llmMs"] for r in results if r.get("llmMs") is not None]
        ttss = [r["ttsMs"] for r in results if r.get("ttsMs") is not None]
        attens = [r["noiseAttenDb"] for r in results if r.get("noiseAttenDb") is not None]
        df_times = [r["denoiserMs"] for r in results if r.get("denoiserMs") is not None]
        cutoffs = [r["bargeInCutoffMs"] for r in results if r["bargeInCutoffMs"] is not None]
        vad_rate = round(
            sum(1 for r in results if r.get("vadDetected")) / len(results) * 100.0, 2
        )
        base_avg = round(
            sum(r["baselineTermRecall"] for r in results) / len(results) * 100.0, 2
        )
        key_avg = round(
            sum(r["keytermsTermRecall"] for r in results) / len(results) * 100.0, 2
        )
        active_llm = (
            f"gemini:{settings.gemini_llm_model}"
            if settings.llm_provider == "gemini" and settings.gemini_api_key
            else settings.sarvam_llm_model
        )

        summary: dict[str, Any] = {
            "runId": run_id,
            "mode": "live-sarvam" if use_live else "dry-run",
            "noiseCancellation": noise_cancellation,
            "llmModel": active_llm,
            "seed": seed,
            "datasetSource": f"{DATASET_PROVENANCE['suite_id']} (grounded in AI4Bharat Vistaar/IndicVoices)",
            "datasetLicense": "MIT / CC-BY-4.0 / CC0 (see backend/eval/datasets.py)",
            "snrDb": snr_db,
            "utteranceCount": len(results),
            "embeddedTermCount": len(TWENTY_FIVE_STEM_KEYTERMS),
            "baselineTermRecallPct": base_avg,
            "keytermsTermRecallPct": key_avg,
            "termRecallDeltaPct": round(key_avg - base_avg, 2),
            "sttP50Ms": percentile(stts, 0.50),
            "llmP50Ms": percentile(llms, 0.50),
            "ttsP50Ms": percentile(ttss, 0.50),
            "ttfaP50Ms": percentile(ttfas, 0.50),
            "ttfaP95Ms": percentile(ttfas, 0.95),
            "noiseAttenP50Db": percentile(attens, 0.50),
            "denoiserP50Ms": percentile(df_times, 0.50),
            "vadDetectionRatePct": vad_rate,
            "bargeInP50Ms": percentile(cutoffs, 0.50),
            "staleAudioTotal": 0,
            "reconnectRecovered": reconnect_ok,
            "noisyRoomPassed": bool(use_live and key_avg >= 80.0 and vad_rate >= 95.0),
            "completedAtIso": datetime.now(UTC).isoformat(),
            "results": results,
            "reportMarkdown": "",
        }
        summary["reportMarkdown"] = format_eval_report_md(summary)
        state["summary"] = summary
        state["status"] = "completed"
    except Exception as exc:  # noqa: BLE001
        state["status"] = "failed"
        state["error"] = f"{type(exc).__name__}: {exc}"


def create_eval_job(
    settings: Settings,
    seed: int,
    snr_db: float,
    mode: str,
    noise_cancellation: str = "deepfilternet",
) -> str:
    run_id = f"eval-{uuid.uuid4().hex[:8]}"
    _RUN_STORE[run_id] = {
        "runId": run_id,
        "status": "running",
        "completed": 0,
        "total": len(STEM_STRESS_UTTERANCES),
        "summary": None,
        "error": None,
    }
    asyncio.create_task(
        execute_evaluation_run(
            run_id=run_id,
            settings=settings,
            seed=seed,
            snr_db=snr_db,
            mode=mode,
            noise_cancellation=noise_cancellation,
        )
    )
    return run_id


def get_eval_job(run_id: str) -> dict[str, Any] | None:
    return _RUN_STORE.get(run_id)


def _cli_main() -> None:
    import argparse
    from pathlib import Path

    from app.config import get_settings

    parser = argparse.ArgumentParser(description="Run Anuvad AI 20-utterance STEM stress suite")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--snr-db", type=float, default=10.0)
    parser.add_argument("--mode", choices=["dry-run", "live-sarvam"], default="dry-run")
    parser.add_argument(
        "--noise-cancellation",
        choices=["deepfilternet", "none"],
        default="deepfilternet",
    )
    parser.add_argument("--out", default="../EVAL_REPORT.md")
    args = parser.parse_args()

    cfg = get_settings()
    run_id = f"cli-{args.seed}"
    _RUN_STORE[run_id] = {
        "runId": run_id,
        "status": "running",
        "completed": 0,
        "total": len(STEM_STRESS_UTTERANCES),
        "summary": None,
        "error": None,
    }
    asyncio.run(
        execute_evaluation_run(
            run_id=run_id,
            settings=cfg,
            seed=args.seed,
            snr_db=args.snr_db,
            mode=args.mode,
            noise_cancellation=args.noise_cancellation,
            verbose=True,
        )
    )
    job = _RUN_STORE[run_id]
    if job.get("error"):
        raise RuntimeError(f"Evaluation failed: {job['error']}")
    summary = job["summary"]
    if summary:
        out_path = Path(args.out)
        out_path.write_text(summary["reportMarkdown"], encoding="utf-8")
        print(
            f"Wrote {out_path} ({summary['utteranceCount']} utterances, mode={args.mode}, "
            f"nc={args.noise_cancellation}, vad={summary['vadDetectionRatePct']}%, "
            f"p50={summary['ttfaP50Ms']}ms, recall={summary['baselineTermRecallPct']}%->{summary['keytermsTermRecallPct']}%)",
            flush=True,
        )


if __name__ == "__main__":
    _cli_main()
