from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

_BOARD_BLOCK_RE = re.compile(r"\[BOARD_JSON\](.*?)\[/BOARD_JSON\]", re.DOTALL)
_CODE_FENCE_RE = re.compile(r"```[\s\S]*?```")
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_MARKDOWN_STYLE_RE = re.compile(r"(\*\*|__|\*|~~|#{1,6}\s+)")
_MULTISPACE_RE = re.compile(r"\s{2,}")

ALLOWED_KINDS = {"formula", "code", "definition", "diagram"}
ALLOWED_PRIMITIVES = {"axes", "vector", "circle", "node", "edge", "curve", "resistor", "label"}


def strip_markdown_for_tts(text: str) -> str:
    """Clean LLM output so Bulbul TTS never reads raw Markdown or JSON tags aloud."""
    without_board = _BOARD_BLOCK_RE.sub(" ", text)
    without_fences = _CODE_FENCE_RE.sub(" ", without_board)
    cleaned = _INLINE_CODE_RE.sub(r"\1", without_fences)
    cleaned = _MARKDOWN_STYLE_RE.sub(" ", cleaned)
    cleaned = cleaned.replace("\\(", " ").replace("\\)", " ").replace("$$", " ").replace("$", " ")
    cleaned = _MULTISPACE_RE.sub(" ", cleaned)
    return cleaned.strip()


def sanitize_board_payload(raw: dict[str, Any], turn_id: int, segment_index: int) -> dict[str, Any] | None:
    """Validate and sanitize structured smartboard payload before sending to browser."""
    kind = str(raw.get("kind", "definition")).lower()
    if kind not in ALLOWED_KINDS:
        kind = "definition"

    title = str(raw.get("title", "Concept Note")).strip()[:120]
    event: dict[str, Any] = {
        "id": f"board-{turn_id}-{segment_index}",
        "turnId": turn_id,
        "segmentIndex": segment_index,
        "kind": kind,
        "title": title or "Concept Note",
        "spokenVisible": True,
        "createdAtMs": int(time.time() * 1000),
    }

    if kind == "formula" and raw.get("latex"):
        event["latex"] = str(raw["latex"]).strip()[:500]
        if raw.get("formulaNote"):
            event["formulaNote"] = str(raw["formulaNote"]).strip()[:240]
    elif kind == "code" and raw.get("code"):
        event["code"] = str(raw["code"])[:1500]
        event["language"] = str(raw.get("language", "python"))[:32]
    elif kind == "diagram" and isinstance(raw.get("diagramPrimitives"), list):
        safe_prims = []
        for prim in raw["diagramPrimitives"][:24]:
            if not isinstance(prim, dict):
                continue
            p_kind = str(prim.get("kind", "")).lower()
            if p_kind not in ALLOWED_PRIMITIVES:
                continue
            safe_prim: dict[str, Any] = {"kind": p_kind}
            for coord in ("x1", "y1", "x2", "y2", "r"):
                if coord in prim and isinstance(prim[coord], (int, float)):
                    safe_prim[coord] = max(-1000.0, min(1000.0, float(prim[coord])))
            if "color" in prim and isinstance(prim["color"], str):
                safe_prim["color"] = prim["color"][:24]
            if "label" in prim and isinstance(prim["label"], str):
                safe_prim["label"] = prim["label"][:48]
            if "points" in prim and isinstance(prim["points"], str):
                safe_prim["points"] = prim["points"][:240]
            safe_prims.append(safe_prim)
        if not safe_prims:
            return None
        event["diagramPrimitives"] = safe_prims
        event["diagramTitle"] = str(raw.get("diagramTitle", title))[:120]
    else:
        definition = str(raw.get("definition") or raw.get("formulaNote") or "").strip()
        if not definition:
            return None
        event["kind"] = "definition"
        event["definition"] = definition[:600]

    return event


def extract_board_events(text: str, turn_id: int) -> tuple[str, list[dict[str, Any]]]:
    """Extract all [BOARD_JSON]...[/BOARD_JSON] events and return (spoken_text, events)."""
    events: list[dict[str, Any]] = []
    for idx, match in enumerate(_BOARD_BLOCK_RE.finditer(text)):
        blob = match.group(1).strip()
        try:
            parsed = json.loads(blob)
            if isinstance(parsed, dict):
                sanitized = sanitize_board_payload(parsed, turn_id=turn_id, segment_index=idx)
                if sanitized:
                    events.append(sanitized)
        except json.JSONDecodeError:
            continue
    spoken = strip_markdown_for_tts(text)
    return spoken, events


@dataclass
class TurnCoordinator:
    """Monotonic generation/turn ID guard to reject stale audio and cancelled segments."""

    current_turn_id: int = 0
    cancelled_turns: set[int] = field(default_factory=set)
    stale_chunks_rejected: int = 0
    barge_in_started_mono: float | None = None
    last_barge_in_cutoff_ms: float | None = None
    vad_speech_end_mono: float | None = None
    stt_final_mono: float | None = None
    llm_first_token_mono: float | None = None
    tts_first_frame_mono: float | None = None

    def begin_new_turn(self, *, interrupted_active_speech: bool = False) -> int:
        if interrupted_active_speech and self.current_turn_id > 0:
            self.cancelled_turns.add(self.current_turn_id)
            self.barge_in_started_mono = time.perf_counter()
        self.current_turn_id += 1
        self.vad_speech_end_mono = None
        self.stt_final_mono = None
        self.llm_first_token_mono = None
        self.tts_first_frame_mono = None
        return self.current_turn_id

    def is_turn_valid(self, turn_id: int) -> bool:
        if turn_id != self.current_turn_id or turn_id in self.cancelled_turns:
            self.stale_chunks_rejected += 1
            return False
        return True

    def mark_barge_in_silence(self) -> float | None:
        if self.barge_in_started_mono is None:
            return None
        cutoff_ms = (time.perf_counter() - self.barge_in_started_mono) * 1000.0
        self.last_barge_in_cutoff_ms = round(cutoff_ms, 2)
        self.barge_in_started_mono = None
        return self.last_barge_in_cutoff_ms

    def compute_server_ttfa_ms(self) -> float | None:
        if self.vad_speech_end_mono is None or self.tts_first_frame_mono is None:
            return None
        delta = (self.tts_first_frame_mono - self.vad_speech_end_mono) * 1000.0
        return round(max(0.0, delta), 2)
