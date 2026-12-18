from __future__ import annotations

import json
import uuid
from datetime import timedelta

from livekit import api as lk_api
from livekit.protocol.agent_dispatch import RoomAgentDispatch
from livekit.protocol.room import RoomConfiguration

from .config import Settings
from .keyterms import sanitize_keyterms


def build_room_name(uid: str, is_guest: bool) -> str:
    short = uuid.uuid4().hex[:10]
    prefix = "guest" if is_guest else "study"
    safe_uid = "".join(ch for ch in uid if ch.isalnum() or ch == "-")[:16] or "user"
    return f"{prefix}-{safe_uid}-{short}"


def mint_room_token(
    *,
    settings: Settings,
    uid: str,
    display_name: str,
    is_guest: bool,
    language: str,
    topic_id: str,
    keyterms: list[str],
) -> tuple[str, str, str, int]:
    """Mint a short-lived, room-scoped LiveKit AccessToken with agent dispatch."""
    accepted_terms, _ = sanitize_keyterms(keyterms)
    room_name = build_room_name(uid, is_guest)
    ttl_seconds = settings.guest_session_ttl_seconds if is_guest else 3600

    room_meta = json.dumps(
        {
            "language": language,
            "topicId": topic_id,
            "keyterms": accepted_terms,
            "isGuest": is_guest,
        },
        ensure_ascii=False,
    )

    token = (
        lk_api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(uid)
        .with_name(display_name[:64])
        .with_metadata(room_meta)
        .with_ttl(timedelta(seconds=ttl_seconds))
        .with_grants(
            lk_api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
        .with_room_config(
            RoomConfiguration(
                agents=[
                    RoomAgentDispatch(
                        agent_name=settings.livekit_agent_name,
                        metadata=room_meta,
                    )
                ]
            )
        )
    )
    return token.to_jwt(), room_name, uid, ttl_seconds


async def push_room_control_event(
    *,
    settings: Settings,
    room_name: str,
    payload: dict,
) -> bool:
    """Publish a reliable control message to a LiveKit room via RoomService."""
    if not settings.livekit_configured:
        return False
    lk = lk_api.LiveKitAPI(
        url=settings.livekit_url,
        api_key=settings.livekit_api_key,
        api_secret=settings.livekit_api_secret,
    )
    try:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        await lk.room.send_data(
            lk_api.SendDataRequest(
                room=room_name,
                data=data,
                kind=lk_api.DataPacket.Kind.RELIABLE,
                topic="anuvad.control",
            )
        )
        return True
    finally:
        await lk.aclose()
