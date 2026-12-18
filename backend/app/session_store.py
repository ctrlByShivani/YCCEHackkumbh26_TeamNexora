from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Literal


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = (len(ordered) - 1) * pct
    lower = math.floor(idx)
    upper = math.ceil(idx)
    if lower == upper:
        return round(ordered[lower], 2)
    weight = idx - lower
    return round(ordered[lower] * (1 - weight) + ordered[upper] * weight, 2)


@dataclass
class TurnTimingRecord:
    turn_id: int
    vad_speech_end_server_ms: float | None = None
    stt_final_ms: float | None = None
    llm_first_token_ms: float | None = None
    tts_first_frame_ms: float | None = None
    server_ttfa_ms: float | None = None
    browser_audible_ttfa_ms: float | None = None
    barge_in_cutoff_ms: float | None = None
    stale_audio_dropped: int = 0
    false_interruption: bool = False
    language: str = "mr-IN"


@dataclass
class RoomSessionState:
    room_name: str
    owner_uid: str
    is_guest: bool
    language: str
    topic_id: str
    keyterms: list[str] = field(default_factory=list)
    active_turn_id: int = 0
    vad_state: Literal["silence", "speech", "barge-in"] = "silence"
    connection_health: Literal["disconnected", "connected", "degraded", "reconnecting"] = (
        "disconnected"
    )
    partial_transcript: str = ""
    stale_audio_events: int = 0
    false_interruptions: int = 0
    last_error: str | None = None
    noise_cancellation_enabled: bool = True
    denoiser_avg_frame_ms: float | None = None
    vad_provider: str = "silero-vad"
    turns: deque[TurnTimingRecord] = field(default_factory=lambda: deque(maxlen=100))
    updated_at_mono: float = field(default_factory=time.monotonic)


class InMemorySessionStore:
    """Thread/async-safe single-process RAM store for active classroom telemetry."""

    def __init__(self) -> None:
        self._rooms: dict[str, RoomSessionState] = {}

    def register_room(
        self,
        *,
        room_name: str,
        owner_uid: str,
        is_guest: bool,
        language: str,
        topic_id: str,
        keyterms: list[str],
        noise_cancellation_enabled: bool = True,
    ) -> RoomSessionState:
        state = RoomSessionState(
            room_name=room_name,
            owner_uid=owner_uid,
            is_guest=is_guest,
            language=language,
            topic_id=topic_id,
            keyterms=list(keyterms),
            connection_health="connected",
            noise_cancellation_enabled=noise_cancellation_enabled,
        )
        self._rooms[room_name] = state
        return state

    def get_room(self, room_name: str) -> RoomSessionState | None:
        return self._rooms.get(room_name)

    def update_keyterms(self, room_name: str, keyterms: list[str]) -> RoomSessionState | None:
        room = self._rooms.get(room_name)
        if room:
            room.keyterms = list(keyterms)
            room.updated_at_mono = time.monotonic()
        return room

    def update_noise_cancellation(
        self,
        room_name: str,
        *,
        enabled: bool,
        avg_frame_ms: float | None = None,
    ) -> RoomSessionState | None:
        room = self._rooms.get(room_name)
        if room:
            room.noise_cancellation_enabled = enabled
            if avg_frame_ms is not None:
                room.denoiser_avg_frame_ms = avg_frame_ms
            room.updated_at_mono = time.monotonic()
        return room

    def record_turn(self, room_name: str, record: TurnTimingRecord) -> None:
        room = self._rooms.get(room_name)
        if not room:
            return
        for existing in room.turns:
            if existing.turn_id == record.turn_id:
                if record.server_ttfa_ms is not None:
                    existing.server_ttfa_ms = record.server_ttfa_ms
                if record.browser_audible_ttfa_ms is not None:
                    existing.browser_audible_ttfa_ms = record.browser_audible_ttfa_ms
                if record.barge_in_cutoff_ms is not None:
                    existing.barge_in_cutoff_ms = record.barge_in_cutoff_ms
                existing.stale_audio_dropped += record.stale_audio_dropped
                room.updated_at_mono = time.monotonic()
                return
        room.turns.append(record)
        room.active_turn_id = max(room.active_turn_id, record.turn_id)
        room.stale_audio_events += record.stale_audio_dropped
        if record.false_interruption:
            room.false_interruptions += 1
        room.updated_at_mono = time.monotonic()

    def snapshot(self, room_name: str | None = None) -> dict:
        rooms = (
            [self._rooms[room_name]]
            if room_name and room_name in self._rooms
            else list(self._rooms.values())
        )
        if not rooms:
            return {
                "connectionHealth": "disconnected",
                "vadState": "silence",
                "vadProvider": "silero-vad",
                "noiseCancellation": "deepfilternet3-onnx",
                "noiseCancellationEnabled": True,
                "denoiserAvgFrameMs": None,
                "activeLanguage": "mr-IN",
                "partialTranscript": "",
                "activeTurnId": 0,
                "keytermsCount": 0,
                "keytermsProviderMode": "saaras-v4-native",
                "sampleCount": 0,
                "serverTtfaP50Ms": None,
                "serverTtfaP95Ms": None,
                "browserTtfaP50Ms": None,
                "browserTtfaP95Ms": None,
                "bargeInCutoffP50Ms": None,
                "staleAudioEvents": 0,
                "falseInterruptions": 0,
                "lastError": None,
                "recentTurns": [],
            }

        latest = max(rooms, key=lambda r: r.updated_at_mono)
        all_turns = [turn for room in rooms for turn in room.turns]
        server_ttfas = [t.server_ttfa_ms for t in all_turns if t.server_ttfa_ms is not None]
        browser_ttfas = [
            t.browser_audible_ttfa_ms for t in all_turns if t.browser_audible_ttfa_ms is not None
        ]
        cutoffs = [t.barge_in_cutoff_ms for t in all_turns if t.barge_in_cutoff_ms is not None]

        return {
            "connectionHealth": latest.connection_health,
            "vadState": latest.vad_state,
            "vadProvider": latest.vad_provider,
            "noiseCancellation": "deepfilternet3-onnx",
            "noiseCancellationEnabled": latest.noise_cancellation_enabled,
            "denoiserAvgFrameMs": latest.denoiser_avg_frame_ms,
            "activeLanguage": latest.language,
            "partialTranscript": latest.partial_transcript,
            "activeTurnId": latest.active_turn_id,
            "keytermsCount": len(latest.keyterms),
            "keytermsProviderMode": "saaras-v4-native",
            "sampleCount": len(server_ttfas) or len(browser_ttfas),
            "serverTtfaP50Ms": percentile(server_ttfas, 0.50),
            "serverTtfaP95Ms": percentile(server_ttfas, 0.95),
            "browserTtfaP50Ms": percentile(browser_ttfas, 0.50),
            "browserTtfaP95Ms": percentile(browser_ttfas, 0.95),
            "bargeInCutoffP50Ms": percentile(cutoffs, 0.50),
            "staleAudioEvents": sum(r.stale_audio_events for r in rooms),
            "falseInterruptions": sum(r.false_interruptions for r in rooms),
            "lastError": latest.last_error,
            "recentTurns": [
                {
                    "turnId": t.turn_id,
                    "vadSpeechEndServerMs": t.vad_speech_end_server_ms,
                    "sttFinalMs": t.stt_final_ms,
                    "llmFirstTokenMs": t.llm_first_token_ms,
                    "ttsFirstFrameMs": t.tts_first_frame_ms,
                    "serverTtfaMs": t.server_ttfa_ms,
                    "browserAudibleTtfaMs": t.browser_audible_ttfa_ms,
                    "bargeInCutoffMs": t.barge_in_cutoff_ms,
                    "staleAudioDropped": t.stale_audio_dropped,
                    "falseInterruption": t.false_interruption,
                    "language": t.language,
                }
                for t in list(latest.turns)[-20:]
            ],
        }


session_store = InMemorySessionStore()
