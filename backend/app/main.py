from __future__ import annotations

import logging
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.auth import rate_limiter, verify_caller
from app.config import Settings, get_settings
from app.keyterms import sanitize_keyterms
from app.livekit_service import mint_room_token, push_room_control_event
from app.session_store import TurnTimingRecord, session_store
from eval.suite import create_eval_job, get_eval_job

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(
    title="Anuvad AI Voice API",
    version="1.0.0",
    docs_url="/docs",
    redoc_url=None,
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


class TokenRequest(BaseModel):
    language: str = Field(default="mr-IN", pattern="^(mr-IN|hi-IN|en-IN)$")
    topicId: str = Field(default="newtons-laws", max_length=64)
    keyterms: list[str] = Field(default_factory=list, max_length=60)
    guestMode: bool = False
    guestId: str | None = Field(default=None, max_length=32)


class KeytermsUpdateRequest(BaseModel):
    roomName: str = Field(..., min_length=3, max_length=80)
    keyterms: list[str] = Field(default_factory=list, max_length=60)


class ClientTelemetryRequest(BaseModel):
    roomName: str = Field(..., min_length=3, max_length=80)
    turnId: int = Field(..., ge=0)
    browserAudibleTtfaMs: float | None = Field(default=None, ge=0, le=30000)
    bargeInCutoffMs: float | None = Field(default=None, ge=0, le=10000)
    staleAudioDropped: int = Field(default=0, ge=0, le=1000)


class EvalRunRequest(BaseModel):
    seed: int = Field(default=2026, ge=0, le=1_000_000)
    snrDb: float = Field(default=10.0, ge=-5.0, le=40.0)
    mode: str = Field(default="dry-run", pattern="^(dry-run|live-sarvam)$")
    noiseCancellation: str = Field(default="deepfilternet", pattern="^(deepfilternet|none)$")


class NoiseCancellationRequest(BaseModel):
    roomName: str = Field(..., min_length=3, max_length=80)
    enabled: bool = True


@app.get("/api/health")
def health(cfg: Annotated[Settings, Depends(get_settings)]) -> dict:
    limitations: list[str] = []
    if not cfg.livekit_configured:
        limitations.append("LiveKit credentials not configured (LIVEKIT_URL / API_KEY / SECRET).")
    if not cfg.sarvam_configured:
        limitations.append("Sarvam API key not configured (SARVAM_API_KEY).")
    if not cfg.firebase_configured:
        limitations.append("Firebase Admin SDK not configured for Google ID token verification.")

    active_llm = (
        f"gemini:{cfg.gemini_llm_model}"
        if cfg.llm_provider == "gemini" and cfg.gemini_api_key
        else cfg.sarvam_llm_model
    )
    return {
        "status": "ok" if (cfg.livekit_configured and cfg.sarvam_configured) else "degraded",
        "livekitConfigured": cfg.livekit_configured,
        "sarvamConfigured": cfg.sarvam_configured,
        "firebaseAdminConfigured": cfg.firebase_configured,
        "guestModeAllowed": cfg.allow_guest_mode,
        "models": {
            "stt": cfg.sarvam_stt_model,
            "tts": cfg.sarvam_tts_model,
            "llm": active_llm,
            "noiseCancellation": "deepfilternet3-onnx" if cfg.use_deepfilternet else "none",
            "vad": "silero-vad",
        },
        "limitations": limitations,
    }


@app.post("/api/livekit/token")
def issue_livekit_token(
    body: TokenRequest,
    request: Request,
    cfg: Annotated[Settings, Depends(get_settings)],
) -> dict:
    caller = verify_caller(
        request,
        guest_mode=body.guestMode,
        guest_id=body.guestId,
        settings=cfg,
    )
    accepted_terms, _ = sanitize_keyterms(body.keyterms)

    active_llm = (
        f"gemini:{cfg.gemini_llm_model}"
        if cfg.llm_provider == "gemini" and cfg.gemini_api_key
        else cfg.sarvam_llm_model
    )
    if not cfg.livekit_configured:
        return {
            "token": "",
            "serverUrl": "",
            "roomName": "",
            "participantIdentity": caller.uid,
            "expiresInSeconds": 0,
            "voiceMode": "setup-required",
            "providerInfo": {
                "stt": cfg.sarvam_stt_model,
                "tts": cfg.sarvam_tts_model,
                "llm": active_llm,
                "keytermsSupported": cfg.sarvam_stt_model == "saaras:v4",
                "agentConfigured": cfg.sarvam_configured,
            },
        }

    jwt_token, room_name, identity, ttl = mint_room_token(
        settings=cfg,
        uid=caller.uid,
        display_name=caller.email or caller.uid,
        is_guest=caller.is_guest,
        language=body.language,
        topic_id=body.topicId,
        keyterms=accepted_terms,
    )
    session_store.register_room(
        room_name=room_name,
        owner_uid=caller.uid,
        is_guest=caller.is_guest,
        language=body.language,
        topic_id=body.topicId,
        keyterms=accepted_terms,
        noise_cancellation_enabled=cfg.use_deepfilternet,
    )
    return {
        "token": jwt_token,
        "serverUrl": cfg.livekit_url,
        "roomName": room_name,
        "participantIdentity": identity,
        "expiresInSeconds": ttl,
        "voiceMode": "livekit",
        "providerInfo": {
            "stt": cfg.sarvam_stt_model,
            "tts": cfg.sarvam_tts_model,
            "llm": active_llm,
            "keytermsSupported": cfg.sarvam_stt_model == "saaras:v4",
            "agentConfigured": cfg.sarvam_configured,
        },
    }


@app.post("/api/session/keyterms")
async def update_session_keyterms(
    body: KeytermsUpdateRequest,
    request: Request,
    cfg: Annotated[Settings, Depends(get_settings)],
) -> dict:
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"keyterms:{client_ip}", cfg.rate_limit_per_minute)

    terms, warnings = sanitize_keyterms(body.keyterms)
    session_store.update_keyterms(body.roomName, terms)
    dispatched = await push_room_control_event(
        settings=cfg,
        room_name=body.roomName,
        payload={"type": "update_keyterms", "keyterms": terms},
    )
    return {
        "accepted": len(terms),
        "roomName": body.roomName,
        "dispatched": dispatched,
        "warnings": warnings,
    }


@app.post("/api/session/noise-cancellation")
async def update_noise_cancellation(
    body: NoiseCancellationRequest,
    request: Request,
    cfg: Annotated[Settings, Depends(get_settings)],
) -> dict:
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"nc:{client_ip}", cfg.rate_limit_per_minute)
    session_store.update_noise_cancellation(body.roomName, enabled=body.enabled)
    dispatched = await push_room_control_event(
        settings=cfg,
        room_name=body.roomName,
        payload={"type": "set_noise_cancellation", "enabled": body.enabled},
    )
    return {"roomName": body.roomName, "enabled": body.enabled, "dispatched": dispatched}


@app.get("/api/telemetry")
def get_telemetry(room_name: str | None = None) -> dict:
    return session_store.snapshot(room_name=room_name)


@app.post("/api/telemetry/client")
def post_client_telemetry(body: ClientTelemetryRequest) -> dict:
    session_store.record_turn(
        body.roomName,
        TurnTimingRecord(
            turn_id=body.turnId,
            browser_audible_ttfa_ms=body.browserAudibleTtfaMs,
            barge_in_cutoff_ms=body.bargeInCutoffMs,
            stale_audio_dropped=body.staleAudioDropped,
        ),
    )
    return {"recorded": True}


@app.post("/api/evaluation/run")
async def start_evaluation(
    body: EvalRunRequest,
    request: Request,
    cfg: Annotated[Settings, Depends(get_settings)],
) -> dict:
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"eval:{client_ip}", 10)
    if body.mode == "live-sarvam" and not cfg.sarvam_configured:
        raise HTTPException(
            status_code=400,
            detail="Live Sarvam evaluation requires SARVAM_API_KEY configured on the backend.",
        )
    run_id = create_eval_job(
        cfg,
        seed=body.seed,
        snr_db=body.snrDb,
        mode=body.mode,
        noise_cancellation=body.noiseCancellation,
    )
    return {"runId": run_id}


@app.get("/api/evaluation/status/{run_id}")
def evaluation_status(run_id: str) -> dict:
    job = get_eval_job(run_id)
    if not job:
        raise HTTPException(status_code=404, detail="Evaluation run not found.")
    return job
