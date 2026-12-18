"""Offline tests for AI Tutor conversation-context integration."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.app.ai_tutor import service
from backend.app.ai_tutor.context import ConversationContextManager
from backend.app.ai_tutor.schemas import TutorResponse


@pytest.fixture
def sarvam_client(monkeypatch):
    client = Mock()
    monkeypatch.setenv("SARVAM_API_KEY", "offline-test-key")
    monkeypatch.setenv("SARVAM_CHAT_MODEL", "sarvam-105b")
    monkeypatch.setattr(service, "SarvamAI", Mock(return_value=client))
    return client


def _completion(content: str):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


def _structured_answer() -> dict:
    return {
        "topic": "Energy",
        "language": "English",
        "explanation": "Energy is the ability to do work.",
        "key_points": ["Energy can change from one form to another."],
        "formula": None,
        "worked_example": None,
        "code_example": None,
        "speech_text": "Energy is the ability to do work.",
    }


def test_first_question_in_session_is_stored(sarvam_client):
    context = ConversationContextManager()
    sarvam_client.chat.completions_v2.return_value = _completion("Answer one.")

    answer = service.generate_tutor_response(
        "What is energy?", session_id="session-a", context_manager=context
    )

    assert answer == "Answer one."
    assert context.get_history("session-a") == [
        {"role": "user", "content": "What is energy?"},
        {"role": "assistant", "content": "Answer one."},
    ]


def test_follow_up_question_uses_previous_history(sarvam_client):
    context = ConversationContextManager()
    sarvam_client.chat.completions_v2.side_effect = [
        _completion("Energy is the ability to do work."),
        _completion("Kinetic energy is energy of motion."),
    ]

    service.generate_tutor_response(
        "What is energy?", session_id="session-a", context_manager=context
    )
    follow_up = service.generate_tutor_response(
        "What is kinetic energy?", session_id="session-a", context_manager=context
    )

    assert follow_up == "Kinetic energy is energy of motion."
    messages = sarvam_client.chat.completions_v2.call_args_list[1].kwargs["messages"]
    assert messages[1:] == [
        {"role": "user", "content": "What is energy?"},
        {"role": "assistant", "content": "Energy is the ability to do work."},
        {"role": "user", "content": "What is kinetic energy?"},
    ]


def test_messages_are_sent_in_chronological_order(sarvam_client):
    context = ConversationContextManager()
    context.add_exchange("session-a", "Question one", "Answer one")
    context.add_exchange("session-a", "Question two", "Answer two")
    sarvam_client.chat.completions_v2.return_value = _completion("Answer three")

    service.generate_tutor_response(
        "Question three", session_id="session-a", context_manager=context
    )

    messages = sarvam_client.chat.completions_v2.call_args.kwargs["messages"]
    assert [message["role"] for message in messages] == [
        "system",
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
    ]
    assert [message["content"] for message in messages[1:]] == [
        "Question one",
        "Answer one",
        "Question two",
        "Answer two",
        "Question three",
    ]


def test_sessions_do_not_share_history(sarvam_client):
    context = ConversationContextManager()
    context.add_exchange("session-a", "A question", "A answer")
    context.add_exchange("session-b", "B question", "B answer")
    sarvam_client.chat.completions_v2.return_value = _completion("A follow-up answer")

    service.generate_tutor_response(
        "A follow-up", session_id="session-a", context_manager=context
    )

    messages = sarvam_client.chat.completions_v2.call_args.kwargs["messages"]
    assert [message["content"] for message in messages[1:]] == [
        "A question",
        "A answer",
        "A follow-up",
    ]
    assert "B question" not in [message["content"] for message in messages]


def test_structured_response_uses_and_updates_history(sarvam_client):
    context = ConversationContextManager()
    context.add_exchange("session-a", "What is energy?", "Energy is the ability to work.")
    sarvam_client.chat.completions_v2.return_value = _completion(
        json.dumps(_structured_answer())
    )

    response = service.generate_structured_tutor_response(
        "Give me the key point.", session_id="session-a", context_manager=context
    )

    assert isinstance(response, TutorResponse)
    messages = sarvam_client.chat.completions_v2.call_args.kwargs["messages"]
    assert messages[1:3] == [
        {"role": "user", "content": "What is energy?"},
        {"role": "assistant", "content": "Energy is the ability to work."},
    ]
    assert messages[3] == {"role": "user", "content": "Give me the key point."}
    stored_history = context.get_history("session-a")
    assert stored_history[-2] == {
        "role": "user",
        "content": "Give me the key point.",
    }
    assert stored_history[-1] == {
        "role": "assistant",
        "content": response.model_dump_json(ensure_ascii=False),
    }


def test_failed_api_request_does_not_store_exchange(sarvam_client, monkeypatch):
    class FakeApiError(Exception):
        pass

    context = ConversationContextManager()
    context.add_exchange("session-a", "Earlier question", "Earlier answer")
    previous_history = context.get_history("session-a")
    sarvam_client.chat.completions_v2.side_effect = FakeApiError("provider failure")
    monkeypatch.setattr(service, "ApiError", FakeApiError)

    with pytest.raises(RuntimeError, match="Sarvam Chat Completions request failed."):
        service.generate_tutor_response(
            "This request fails.", session_id="session-a", context_manager=context
        )

    assert context.get_history("session-a") == previous_history


def test_clearing_session_resets_context(sarvam_client):
    context = ConversationContextManager()
    context.add_exchange("session-a", "Old question", "Old answer")
    context.clear_session("session-a")
    sarvam_client.chat.completions_v2.return_value = _completion("New answer")

    service.generate_tutor_response(
        "New question", session_id="session-a", context_manager=context
    )

    messages = sarvam_client.chat.completions_v2.call_args.kwargs["messages"]
    assert messages[1:] == [{"role": "user", "content": "New question"}]
    assert context.get_history("session-a") == [
        {"role": "user", "content": "New question"},
        {"role": "assistant", "content": "New answer"},
    ]


def test_calls_without_context_keep_existing_message_shape(sarvam_client):
    sarvam_client.chat.completions_v2.side_effect = [
        _completion("Plain answer."),
        _completion(json.dumps(_structured_answer())),
    ]

    assert service.generate_tutor_response("Plain question.") == "Plain answer."
    structured = service.generate_structured_tutor_response("Structured question.")

    assert isinstance(structured, TutorResponse)
    plain_messages = sarvam_client.chat.completions_v2.call_args_list[0].kwargs[
        "messages"
    ]
    structured_messages = sarvam_client.chat.completions_v2.call_args_list[1].kwargs[
        "messages"
    ]
    assert len(plain_messages) == 2
    assert plain_messages[1] == {"role": "user", "content": "Plain question."}
    assert len(structured_messages) == 2
    assert structured_messages[1] == {
        "role": "user",
        "content": "Structured question.",
    }
