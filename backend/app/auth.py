from __future__ import annotations

import json
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, Request, status

from .config import Settings, get_settings

try:
    import firebase_admin
    from firebase_admin import auth as fb_auth
    from firebase_admin import credentials
except ImportError:  # pragma: no cover
    firebase_admin = None  # type: ignore[assignment]
    fb_auth = None  # type: ignore[assignment]
    credentials = None  # type: ignore[assignment]

_firebase_initialized = False


def _ensure_firebase_app(settings: Settings) -> bool:
    global _firebase_initialized
    if _firebase_initialized:
        return True
    if firebase_admin is None or not settings.firebase_configured:
        return False
    if firebase_admin._apps:
        _firebase_initialized = True
        return True

    if settings.firebase_service_account_json:
        info = json.loads(settings.firebase_service_account_json)
        cred = credentials.Certificate(info)
        firebase_admin.initialize_app(cred)
    elif settings.firebase_service_account_path:
        path = Path(settings.firebase_service_account_path)
        if not path.exists():
            return False
        cred = credentials.Certificate(str(path))
        firebase_admin.initialize_app(cred)
    else:
        firebase_admin.initialize_app(options={"projectId": settings.firebase_project_id})

    _firebase_initialized = True
    return True


@dataclass(frozen=True)
class AuthenticatedCaller:
    uid: str
    is_guest: bool
    email: str | None = None


class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit_per_minute: int) -> None:
        now = time.monotonic()
        bucket = self._hits[key]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= limit_per_minute:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please wait briefly before starting another session.",
            )
        bucket.append(now)


rate_limiter = SlidingWindowRateLimiter()


def verify_caller(
    request: Request,
    guest_mode: bool = False,
    guest_id: str | None = None,
    settings: Settings | None = None,
) -> AuthenticatedCaller:
    cfg = settings or get_settings()
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"auth:{client_ip}", cfg.rate_limit_per_minute)

    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if not token:
            raise HTTPException(status_code=401, detail="Empty bearer token.")
        if not _ensure_firebase_app(cfg) or fb_auth is None:
            raise HTTPException(
                status_code=503,
                detail="Server Firebase Admin SDK is not configured to verify ID tokens.",
            )
        try:
            decoded = fb_auth.verify_id_token(token)
        except Exception as exc:
            raise HTTPException(status_code=401, detail=f"Invalid Firebase ID token: {exc}") from exc
        return AuthenticatedCaller(
            uid=str(decoded.get("uid", "")),
            is_guest=False,
            email=decoded.get("email"),
        )

    if guest_mode:
        if not cfg.allow_guest_mode:
            raise HTTPException(
                status_code=403,
                detail="Guest demo mode is disabled by the server operator.",
            )
        safe_guest = "".join(ch for ch in (guest_id or "anon") if ch.isalnum() or ch == "-")[:24]
        return AuthenticatedCaller(uid=f"guest-{safe_guest or 'anon'}", is_guest=True)

    raise HTTPException(
        status_code=401,
        detail="Authentication required. Sign in with Google or use operator-enabled guest mode.",
    )
