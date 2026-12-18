"""Offline tests for multilingual Anuvaad tutor request handling."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.app.ai_tutor import service


@pytest.fixture
def sarvam_client(monkeypatch):
    client = Mock()
    monkeypatch.setenv("SARVAM_API_KEY", "offline-test-key")
    monkeypatch.setenv("SARVAM_CHAT_MODEL", "sarvam-105b")
    monkeypatch.setattr(service, "SarvamAI", Mock(return_value=client))
    return client


def _set_text_response(client, answer: str = "Mock answer") -> None:
    client.chat.completions_v2.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=answer))]
    )


@pytest.mark.parametrize(
    ("question", "language"),
    [
        ("Explain acceleration in simple terms.", "English"),
        ("न्यूटनचा दुसरा नियम समजावून सांगा.", "Hindi"),
        ("त्वरण म्हणजे काय ते समजावून सांगा.", "Marathi"),
        ("Force म्हणजे काय? Simple example द्या.", "Hinglish"),
    ],
    ids=["english", "hindi", "marathi", "hinglish"],
)
def test_question_and_preferred_language_are_passed_to_sarvam(
    sarvam_client, question, language
):
    _set_text_response(sarvam_client)

    answer = service.generate_tutor_response(question, preferred_language=language)

    assert answer == "Mock answer"
    messages = sarvam_client.chat.completions_v2.call_args.kwargs["messages"]
    assert messages[1]["content"] == (
        "Preferred response language: " + language + "\n\n" + question
    )


def test_regional_question_preserves_english_stem_terms_in_request(sarvam_client):
    question = (
        "मराठीत समजावून सांगा: Newton's Second Law relates force, mass, "
        "and acceleration."
    )
    _set_text_response(sarvam_client, "Mock Marathi answer with STEM terms.")

    service.generate_tutor_response(question, preferred_language="Marathi")

    messages = sarvam_client.chat.completions_v2.call_args.kwargs["messages"]
    assert question in messages[1]["content"]
    assert "Preserve important English STEM terms" in messages[0]["content"]


def test_structured_response_retains_requested_language(sarvam_client):
    structured_answer = {
        "topic": "गती",
        "language": "Hindi",
        "explanation": "यह एक नमूना व्याख्या है।",
        "key_points": ["यह एक मुख्य बिंदु है।"],
        "formula": None,
        "worked_example": None,
        "code_example": None,
        "speech_text": "यह बोलने के लिए नमूना पाठ है।",
    }
    _set_text_response(sarvam_client, json.dumps(structured_answer, ensure_ascii=False))

    response = service.generate_structured_tutor_response(
        "गति क्या है?", preferred_language="Hindi"
    )

    assert response.language == "Hindi"
    messages = sarvam_client.chat.completions_v2.call_args.kwargs["messages"]
    assert messages[1]["content"].startswith(
        "Preferred response language: Hindi\n\n"
    )


def test_unsupported_preference_is_passed_without_rejection(sarvam_client):
    _set_text_response(sarvam_client)

    answer = service.generate_tutor_response(
        "Explain energy.", preferred_language="Esperanto"
    )

    assert answer == "Mock answer"
    messages = sarvam_client.chat.completions_v2.call_args.kwargs["messages"]
    assert messages[1]["content"] == (
        "Preferred response language: Esperanto\n\nExplain energy."
    )


@pytest.mark.parametrize("language", [None, "", "   "], ids=["none", "empty", "spaces"])
def test_missing_or_blank_preference_uses_question_without_language_prefix(
    sarvam_client, language
):
    _set_text_response(sarvam_client)

    service.generate_tutor_response("Explain energy.", preferred_language=language)

    messages = sarvam_client.chat.completions_v2.call_args.kwargs["messages"]
    assert messages[1]["content"] == "Explain energy."
