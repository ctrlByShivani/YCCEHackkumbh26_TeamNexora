from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterable
from typing import Any

from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    ModelSettings,
    cli,
    metrics,
)
from livekit.agents.voice import room_io
from livekit.plugins import google as lk_google
from livekit.plugins import sarvam, silero

from agent.deepfilternet import DeepFilterNet3Denoiser, DeepFilterNetFrameProcessor
from agent.prompts import build_tutor_instructions
from agent.smartboard_parser import TurnCoordinator, extract_board_events, strip_markdown_for_tts
from app.config import Settings, get_settings
from app.keyterms import sanitize_keyterms
from app.session_store import TurnTimingRecord, session_store

load_dotenv()
logger = logging.getLogger("anuvad.agent")


def pick_speaker_for_language(language: str, settings: Settings) -> str:
    if language == "mr-IN":
        return settings.sarvam_tts_speaker_mr
    if language == "hi-IN":
        return settings.sarvam_tts_speaker_hi
    return settings.sarvam_tts_speaker_en


class AnuvadStemAgent(Agent):
    """Streaming vernacular STEM tutor with synchronized smartboard & turn-ID guard."""

    def __init__(
        self,
        *,
        room: rtc.Room,
        coordinator: TurnCoordinator,
        language: str,
        topic_id: str,
        keyterms: list[str],
    ) -> None:
        super().__init__(
            instructions=build_tutor_instructions(
                language=language,
                topic_id=topic_id,
                keyterms=keyterms,
            )
        )
        self._room = room
        self._coordinator = coordinator

    async def on_enter(self) -> None:
        await self.session.generate_reply(
            instructions=(
                "Greet the student briefly in the active language and invite their first STEM "
                "question on the chosen topic in one warm sentence."
            )
        )

    async def tts_node(
        self,
        text: AsyncIterable[str],
        model_settings: ModelSettings,
    ) -> AsyncIterable[rtc.AudioFrame]:
        turn_id = self._coordinator.current_turn_id
        buffer = ""
        sent_board = False
        first_chunk_seen = False

        async def _sanitized_text_stream() -> AsyncIterable[str]:
            nonlocal buffer, sent_board, first_chunk_seen
            async for delta in text:
                if not self._coordinator.is_turn_valid(turn_id):
                    return
                if not first_chunk_seen:
                    first_chunk_seen = True
                    self._coordinator.llm_first_token_mono = time.perf_counter()

                buffer += delta
                while "[/BOARD_JSON]" in buffer:
                    pre, rest = buffer.split("[/BOARD_JSON]", 1)
                    if "[BOARD_JSON]" in pre:
                        spoken_part, json_part = pre.split("[BOARD_JSON]", 1)
                        _, events = extract_board_events(
                            f"[BOARD_JSON]{json_part}[/BOARD_JSON]",
                            turn_id=turn_id,
                        )
                        for ev in events:
                            asyncio.create_task(self._publish_data("anuvad.smartboard", ev))
                            sent_board = True
                        clean = strip_markdown_for_tts(spoken_part)
                        if clean:
                            yield clean + " "
                    else:
                        clean = strip_markdown_for_tts(pre)
                        if clean:
                            yield clean + " "
                    buffer = rest

                if "[BOARD_JSON]" not in buffer and len(buffer) >= 18:
                    clean = strip_markdown_for_tts(buffer)
                    buffer = ""
                    if clean:
                        yield clean

            if buffer and self._coordinator.is_turn_valid(turn_id):
                spoken, events = extract_board_events(buffer, turn_id=turn_id)
                for ev in events:
                    asyncio.create_task(self._publish_data("anuvad.smartboard", ev))
                if spoken:
                    yield spoken

        first_audio_emitted = False
        async for frame in Agent.default.tts_node(self, _sanitized_text_stream(), model_settings):
            if not self._coordinator.is_turn_valid(turn_id):
                return
            if not first_audio_emitted:
                first_audio_emitted = True
                self._coordinator.tts_first_frame_mono = time.perf_counter()
                ttfa = self._coordinator.compute_server_ttfa_ms()
                asyncio.create_task(
                    self._publish_data(
                        "anuvad.telemetry",
                        {
                            "type": "turn_ttfa",
                            "turnId": turn_id,
                            "serverTtfaMs": ttfa,
                            "vadSpeechEndMonoMs": (
                                round(self._coordinator.vad_speech_end_mono * 1000.0, 2)
                                if self._coordinator.vad_speech_end_mono
                                else None
                            ),
                            "boardSynced": sent_board,
                        },
                    )
                )
            yield frame

    async def _publish_data(self, topic: str, payload: dict[str, Any]) -> None:
        try:
            encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            await self._room.local_participant.publish_data(
                encoded,
                reliable=True,
                topic=topic,
            )
        except (RuntimeError, ValueError, OSError):
            logger.debug("Failed publishing data packet on topic %s", topic)


def prewarm(proc: JobProcess) -> None:
    cfg = get_settings()
    proc.userdata["vad"] = silero.VAD.load(
        min_speech_duration=cfg.silero_min_speech_ms / 1000.0,
        min_silence_duration=cfg.silero_min_silence_ms / 1000.0,
        activation_threshold=cfg.silero_vad_threshold,
    )
    try:
        proc.userdata["denoiser"] = DeepFilterNet3Denoiser()
    except (OSError, RuntimeError, FileNotFoundError) as exc:
        logger.warning("DeepFilterNet3 prewarm skipped: %s", exc)
        proc.userdata["denoiser"] = None


server = AgentServer()
server.setup_fnc = prewarm


@server.rtc_session(agent_name="anuvad-stem-tutor")
async def entrypoint(ctx: JobContext) -> None:
    settings = get_settings()
    if not settings.sarvam_configured:
        raise RuntimeError("SARVAM_API_KEY must be set before running the LiveKit voice worker.")

    await ctx.connect()
    meta: dict[str, Any] = {}
    if ctx.job.metadata:
        try:
            meta = json.loads(ctx.job.metadata)
        except json.JSONDecodeError:
            meta = {}

    language = str(meta.get("language", "mr-IN"))
    topic_id = str(meta.get("topicId", "newtons-laws"))
    raw_terms = meta.get("keyterms", [])
    keyterms, _ = sanitize_keyterms(raw_terms if isinstance(raw_terms, list) else [])

    coordinator = TurnCoordinator()
    vad = ctx.proc.userdata.get("vad") or silero.VAD.load(
        min_speech_duration=settings.silero_min_speech_ms / 1000.0,
        min_silence_duration=settings.silero_min_silence_ms / 1000.0,
        activation_threshold=settings.silero_vad_threshold,
    )
    denoiser = ctx.proc.userdata.get("denoiser")
    if denoiser is None and settings.use_deepfilternet:
        denoiser = DeepFilterNet3Denoiser()
    df_processor = (
        DeepFilterNetFrameProcessor(denoiser=denoiser, enabled=settings.use_deepfilternet)
        if denoiser is not None
        else None
    )

    stt_provider = sarvam.STTRealtime(
        language=language,
        model=settings.sarvam_stt_model,
        mode=settings.sarvam_stt_mode,
        stream_type="fast",
        endpointing="vad",
        keyterms=keyterms or None,
    )
    tts_provider = sarvam.TTS(
        model=settings.sarvam_tts_model,
        target_language_code=language,
        speaker=pick_speaker_for_language(language, settings),
        output_audio_codec="linear16",
        speech_sample_rate=24000,
        min_buffer_size=36,
        max_chunk_length=120,
    )

    if settings.llm_provider == "gemini" and settings.gemini_api_key:
        llm_provider = lk_google.LLM(
            model=settings.gemini_llm_model,
            api_key=settings.gemini_api_key,
            thinking_config={"thinking_level": "minimal"},
            max_output_tokens=220,
        )
    else:
        llm_provider = sarvam.LLM(model=settings.sarvam_llm_model)

    session = AgentSession(
        stt=stt_provider,
        vad=vad,
        llm=llm_provider,
        tts=tts_provider,
        stt_context_options={"keyterms": keyterms} if keyterms else None,
        turn_handling={
            "turn_detection": "vad",
            "endpointing": {"mode": "fixed", "min_delay": 0.12, "max_delay": 0.75},
            "interruption": {
                "enabled": True,
                "mode": "vad",
                "min_duration": 0.16,
                "resume_false_interruption": True,
                "false_interruption_timeout": 1.2,
            },
            "preemptive_generation": {"enabled": True, "preemptive_tts": False},
        },
        aec_warmup_duration=1.5,
    )

    async def publish(topic: str, payload: dict[str, Any]) -> None:
        await ctx.room.local_participant.publish_data(
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            reliable=True,
            topic=topic,
        )

    @session.on("user_state_changed")
    def _on_user_state(ev: Any) -> None:
        room_state = session_store.get_room(ctx.room.name)
        if ev.new_state == "speaking":
            was_speaking = session.current_speech is not None
            new_turn = coordinator.begin_new_turn(interrupted_active_speech=was_speaking)
            if was_speaking:
                session.interrupt()
                cutoff = coordinator.mark_barge_in_silence()
                asyncio.create_task(
                    publish(
                        "anuvad.control",
                        {
                            "type": "barge_in_interrupt",
                            "turnId": new_turn,
                            "bargeInCutoffMs": cutoff,
                        },
                    )
                )
            if room_state:
                room_state.vad_state = "barge-in" if was_speaking else "speech"
        elif ev.new_state == "listening" and ev.old_state == "speaking":
            coordinator.vad_speech_end_mono = time.perf_counter()
            if room_state:
                room_state.vad_state = "silence"
        if df_processor is not None:
            session_store.update_noise_cancellation(
                ctx.room.name,
                enabled=df_processor.enabled,
                avg_frame_ms=df_processor.avg_frame_ms if df_processor.frames_processed else None,
            )
            asyncio.create_task(
                publish(
                    "anuvad.telemetry",
                    {
                        "type": "audio_pipeline",
                        "vadState": room_state.vad_state if room_state else "silence",
                        "vadProvider": "silero-vad",
                        "noiseCancellationEnabled": df_processor.enabled,
                        "denoiserAvgFrameMs": (
                            df_processor.avg_frame_ms if df_processor.frames_processed else None
                        ),
                    },
                )
            )

    @session.on("user_input_transcribed")
    def _on_transcribed(ev: Any) -> None:
        if ev.is_final:
            coordinator.stt_final_mono = time.perf_counter()
        room_state = session_store.get_room(ctx.room.name)
        if room_state:
            room_state.partial_transcript = "" if ev.is_final else ev.transcript
        asyncio.create_task(
            publish(
                "anuvad.transcript",
                {
                    "id": f"st-{coordinator.current_turn_id}-{int(ev.is_final)}",
                    "turnId": coordinator.current_turn_id,
                    "speaker": "student",
                    "text": ev.transcript,
                    "isFinal": bool(ev.is_final),
                    "language": ev.language,
                    "timestampMs": int(time.time() * 1000),
                },
            )
        )

    @session.on("conversation_item_added")
    def _on_item_added(ev: Any) -> None:
        msg = ev.item
        role = getattr(msg, "role", None)
        if role != "assistant":
            return
        interrupted = bool(getattr(msg, "interrupted", False))
        raw_text = getattr(msg, "text_content", "") or ""
        spoken = strip_markdown_for_tts(raw_text)
        turn_id = coordinator.current_turn_id
        asyncio.create_task(
            publish(
                "anuvad.transcript",
                {
                    "id": f"tu-{turn_id}",
                    "turnId": turn_id,
                    "speaker": "tutor",
                    "text": spoken,
                    "isFinal": True,
                    "cancelled": interrupted,
                    "spokenDelivered": not interrupted,
                    "timestampMs": int(time.time() * 1000),
                },
            )
        )

    @session.on("metrics_collected")
    def _on_metrics(ev: Any) -> None:
        m = ev.metrics
        if isinstance(m, metrics.TTSMetrics):
            ttfb_ms = round(m.ttfb * 1000.0, 2) if getattr(m, "ttfb", None) is not None else None
            if ttfb_ms is not None:
                session_store.record_turn(
                    ctx.room.name,
                    TurnTimingRecord(
                        turn_id=coordinator.current_turn_id,
                        server_ttfa_ms=coordinator.compute_server_ttfa_ms() or ttfb_ms,
                        barge_in_cutoff_ms=coordinator.last_barge_in_cutoff_ms,
                        stale_audio_dropped=coordinator.stale_chunks_rejected,
                        language=language,
                    ),
                )

    @ctx.room.on("data_received")
    def _on_data_received(packet: rtc.DataPacket) -> None:
        if packet.topic != "anuvad.control":
            return
        try:
            msg = json.loads(packet.data.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return
        msg_type = msg.get("type")
        if msg_type == "update_keyterms":
            terms, _ = sanitize_keyterms(msg.get("keyterms", []))
            stt_provider.update_options(keyterms=terms or None)
            session_store.update_keyterms(ctx.room.name, terms)
            asyncio.create_task(
                publish(
                    "anuvad.telemetry",
                    {"type": "keyterms_updated", "count": len(terms)},
                )
            )
        elif msg_type == "update_language":
            new_lang = str(msg.get("language", language))
            if new_lang in ("mr-IN", "hi-IN", "en-IN"):
                stt_provider.update_options(language=new_lang)
                tts_provider.update_options(
                    target_language_code=new_lang,
                    speaker=pick_speaker_for_language(new_lang, settings),
                )
        elif msg_type == "set_noise_cancellation" and df_processor is not None:
            enabled = bool(msg.get("enabled", True))
            df_processor.enabled = enabled
            session_store.update_noise_cancellation(ctx.room.name, enabled=enabled)
            asyncio.create_task(
                publish(
                    "anuvad.telemetry",
                    {
                        "type": "audio_pipeline",
                        "noiseCancellationEnabled": enabled,
                        "denoiserAvgFrameMs": df_processor.avg_frame_ms,
                    },
                )
            )

    agent = AnuvadStemAgent(
        room=ctx.room,
        coordinator=coordinator,
        language=language,
        topic_id=topic_id,
        keyterms=keyterms,
    )
    await session.start(
        agent=agent,
        room=ctx.room,
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(
                sample_rate=16000,
                num_channels=1,
                frame_size_ms=50,
                noise_cancellation=df_processor,
                auto_gain_control=True,
            )
        ),
    )


if __name__ == "__main__":
    cli.run_app(server)
