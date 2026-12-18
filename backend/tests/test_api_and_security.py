from __future__ import annotations

import json
from urllib.parse import urlencode

from fastapi.testclient import TestClient

from app.auth import rate_limiter
from app.config import Settings, get_settings
from app.keyterms import MAX_ENCODED_BYTES, MAX_KEYTERMS, sanitize_keyterms
from app.main import app


def test_health_endpoint_reports_unconfigured_when_keys_blank() -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        livekit_url="",
        livekit_api_key="",
        livekit_api_secret="",
        sarvam_api_key="",
        gemini_api_key="",
        firebase_service_account_path="",
        firebase_project_id="",
    )
    try:
        client = TestClient(app)
        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "degraded"
        assert data["models"]["stt"] == "saaras:v4"
        assert data["models"]["tts"] == "bulbul:v4-flash"
        assert data["models"]["llm"] == "sarvam-105b-conversations"
    finally:
        app.dependency_overrides.clear()


def test_health_endpoint_reports_configured_gemini_and_sarvam() -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        livekit_url="wss://example.livekit.cloud",
        livekit_api_key="lk_key",
        livekit_api_secret="lk_secret",
        sarvam_api_key="sk_test",
        llm_provider="gemini",
        gemini_api_key="gem_test",
        gemini_llm_model="gemini-3.5-flash-lite",
    )
    try:
        client = TestClient(app)
        resp = client.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["models"]["llm"] == "gemini:gemini-3.5-flash-lite"
    finally:
        app.dependency_overrides.clear()


def test_livekit_token_rejects_unauthenticated_when_not_guest() -> None:
    rate_limiter._hits.clear()
    client = TestClient(app)
    resp = client.post(
        "/api/livekit/token",
        json={"language": "mr-IN", "topicId": "newtons-laws", "guestMode": False},
    )
    assert resp.status_code == 401


def test_livekit_token_returns_setup_required_when_livekit_blank() -> None:
    rate_limiter._hits.clear()
    app.dependency_overrides[get_settings] = lambda: Settings(
        livekit_url="",
        livekit_api_key="",
        livekit_api_secret="",
        allow_guest_mode=True,
    )
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/livekit/token",
            json={
                "language": "mr-IN",
                "topicId": "eigenvalues",
                "keyterms": ["eigenvalue", "determinant"],
                "guestMode": True,
                "guestId": "demo123",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["voiceMode"] == "setup-required"
        assert body["participantIdentity"] == "guest-demo123"
        assert body["providerInfo"]["keytermsSupported"] is True
    finally:
        app.dependency_overrides.clear()


def test_guest_mode_blocked_when_operator_disables_it() -> None:
    rate_limiter._hits.clear()
    app.dependency_overrides[get_settings] = lambda: Settings(allow_guest_mode=False)
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/livekit/token",
            json={"language": "hi-IN", "topicId": "dijkstra", "guestMode": True},
        )
        assert resp.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_sanitize_keyterms_respects_50_terms_and_8kb_limit() -> None:
    long_terms = [f"term-{i}-{'x' * 70}" for i in range(60)]
    accepted, warnings = sanitize_keyterms(long_terms)
    assert len(accepted) == MAX_KEYTERMS
    assert all(len(t) <= 64 for t in accepted)
    assert len(warnings) > 0

    devanagari_heavy = [f"{i:02d}_" + ("क" * 58) for i in range(30)]
    accepted_dev, dev_warnings = sanitize_keyterms(devanagari_heavy)
    encoded_size = len(urlencode({"keyterms": json.dumps(accepted_dev)}))
    assert encoded_size <= MAX_ENCODED_BYTES
    assert any("8 KB" in w for w in dev_warnings)


def test_telemetry_starts_unmeasured() -> None:
    from app.session_store import session_store

    session_store._rooms.clear()
    client = TestClient(app)
    resp = client.get("/api/telemetry")
    assert resp.status_code == 200
    data = resp.json()
    assert data["serverTtfaP50Ms"] is None
    assert data["sampleCount"] == 0
