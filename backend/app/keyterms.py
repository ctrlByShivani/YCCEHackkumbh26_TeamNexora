from __future__ import annotations

import json
from urllib.parse import urlencode

MAX_KEYTERMS = 50
MAX_KEYTERM_CHARS = 64
MAX_ENCODED_BYTES = 7800  # Leaves headroom below Sarvam's ~8 KB WebSocket handshake URL cap


def sanitize_keyterms(raw_terms: list[str] | None) -> tuple[list[str], list[str]]:
    """Validate and clamp STEM keyterms against Sarvam Saaras v4 handshake limits.

    Returns (accepted_terms, warnings).
    """
    if not raw_terms:
        return [], []

    warnings: list[str] = []
    deduped: list[str] = []
    seen: set[str] = set()

    for raw in raw_terms:
        cleaned = " ".join(str(raw).split()).strip()
        if not cleaned:
            continue
        if len(cleaned) > MAX_KEYTERM_CHARS:
            cleaned = cleaned[:MAX_KEYTERM_CHARS].rstrip()
            warnings.append(f"Truncated keyterm to {MAX_KEYTERM_CHARS} chars: {cleaned}")
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)

        if len(deduped) >= MAX_KEYTERMS:
            warnings.append(f"Ignored extra keyterms beyond limit of {MAX_KEYTERMS}")
            break

        candidate = [*deduped, cleaned]
        encoded_len = len(urlencode({"keyterms": json.dumps(candidate)}))
        if encoded_len > MAX_ENCODED_BYTES:
            warnings.append(
                "Stopped adding keyterms to stay within Sarvam 8 KB WebSocket URL limit"
            )
            break
        deduped.append(cleaned)

    return deduped, warnings
