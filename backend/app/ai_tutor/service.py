"""Minimal service for generating Anuvaad STEM tutor responses."""

import json
import os

from pydantic import ValidationError
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from .context import ConversationContextManager
from .prompts import SYSTEM_PROMPT
from .schemas import TutorResponse


def _build_messages(
    question: str,
    preferred_language: str | None,
    system_prompt: str,
    context_manager: ConversationContextManager | None,
    session_id: str | None,
) -> list[dict[str, str]]:
    if not question or not question.strip():
        raise ValueError("question must not be empty")

    if (context_manager is None) != (session_id is None):
        raise ValueError("context_manager and session_id must be provided together")

    history = (
        context_manager.get_history(session_id)
        if context_manager is not None and session_id is not None
        else []
    )

    user_content = question.strip()
    if preferred_language and preferred_language.strip():
        user_content = (
            "Preferred response language: "
            + preferred_language.strip()
            + "\n\n"
            + user_content
        )

    return [
        {"role": "system", "content": system_prompt},
        *history,
        {"role": "user", "content": user_content},
    ]


def _request_sarvam_completion(messages: list[dict[str, str]]) -> str:
    api_key = os.getenv("SARVAM_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY environment variable is required.")

    model = os.getenv("SARVAM_CHAT_MODEL", "sarvam-105b").strip() or "sarvam-105b"
    client = SarvamAI(api_subscription_key=api_key)
    try:
        response = client.chat.completions_v2(model=model, messages=messages)
    except ApiError:
        raise RuntimeError("Sarvam Chat Completions request failed.") from None

    try:
        answer = response.choices[0].message.content
    except (AttributeError, IndexError, TypeError):
        raise RuntimeError("Sarvam returned an unexpected response.") from None

    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("Sarvam returned an empty response.")

    return answer.strip()


def _store_exchange(
    context_manager: ConversationContextManager | None,
    session_id: str | None,
    question: str,
    assistant_response: str,
) -> None:
    if context_manager is not None and session_id is not None:
        context_manager.add_exchange(
            session_id, question.strip(), assistant_response
        )


def generate_tutor_response(
    question: str,
    preferred_language: str | None = None,
    *,
    session_id: str | None = None,
    context_manager: ConversationContextManager | None = None,
) -> str:
    """Generate a tutor answer for a student's question."""
    messages = _build_messages(
        question, preferred_language, SYSTEM_PROMPT, context_manager, session_id
    )
    answer = _request_sarvam_completion(messages)
    _store_exchange(context_manager, session_id, question, answer)
    return answer


def generate_structured_tutor_response(
    question: str,
    preferred_language: str | None = None,
    *,
    session_id: str | None = None,
    context_manager: ConversationContextManager | None = None,
) -> TutorResponse:
    """Generate and validate a structured tutor answer."""
    schema_json = json.dumps(TutorResponse.model_json_schema(), ensure_ascii=False)
    structured_system_prompt = (
        SYSTEM_PROMPT
        + "\n\nReturn exactly one JSON object matching this JSON Schema. "
        + "Do not include Markdown fences or text outside the JSON object.\n"
        + schema_json
    )
    messages = _build_messages(
        question,
        preferred_language,
        structured_system_prompt,
        context_manager,
        session_id,
    )
    response_text = _request_sarvam_completion(messages)

    try:
        response_data = json.loads(response_text)
    except json.JSONDecodeError:
        raise RuntimeError("Sarvam returned invalid structured response JSON.") from None

    try:
        tutor_response = TutorResponse.model_validate(response_data)
    except ValidationError:
        raise RuntimeError(
            "Sarvam response did not match the TutorResponse schema."
        ) from None

    _store_exchange(
        context_manager,
        session_id,
        question,
        tutor_response.model_dump_json(ensure_ascii=False),
    )
    return tutor_response
