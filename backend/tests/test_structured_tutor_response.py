"""Offline tests for structured AI Tutor responses."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.app.ai_tutor import service
from backend.app.ai_tutor.schemas import TutorResponse


MOCK_API_KEY = "offline-test-key"


@pytest.fixture
def sarvam_client(monkeypatch):
    client = Mock()
    monkeypatch.setenv("SARVAM_API_KEY", MOCK_API_KEY)
    monkeypatch.setenv("SARVAM_CHAT_MODEL", "sarvam-105b")
    monkeypatch.setattr(service, "SarvamAI", Mock(return_value=client))
    return client


def _set_completion(client, content: str) -> None:
    client.chat.completions_v2.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
    )


def _valid_payload() -> dict:
    return {
        "topic": "Newton's Second Law",
        "language": "English",
        "explanation": "Force is the product of mass and acceleration.",
        "key_points": ["More force causes more acceleration."],
        "formula": "F = ma",
        "worked_example": "For 2 kg at 3 m/s², F = 2 × 3 = 6 N.",
        "code_example": None,
        "speech_text": "Force equals mass multiplied by acceleration.",
    }


def _generate(client, payload: dict, preferred_language: str | None = None):
    _set_completion(client, json.dumps(payload))
    return service.generate_structured_tutor_response(
        "Explain Newton's Second Law.", preferred_language
    )


def test_valid_structured_stem_response(sarvam_client):
    response = _generate(sarvam_client, _valid_payload())

    assert response.topic == "Newton's Second Law"
    assert response.explanation == "Force is the product of mass and acceleration."
    assert response.key_points == ["More force causes more acceleration."]
    assert response.formula == "F = ma"


def test_returns_tutor_response_instance(sarvam_client):
    response = _generate(sarvam_client, _valid_payload())

    assert isinstance(response, TutorResponse)


def test_invalid_json_is_reported(sarvam_client):
    _set_completion(sarvam_client, "{not valid JSON")

    with pytest.raises(
        RuntimeError, match="Sarvam returned invalid structured response JSON."
    ):
        service.generate_structured_tutor_response("Explain force.")


def test_missing_required_fields_are_not_fabricated(sarvam_client):
    payload = _valid_payload()
    del payload["explanation"]
    _set_completion(sarvam_client, json.dumps(payload))

    with pytest.raises(
        RuntimeError, match="Sarvam response did not match the TutorResponse schema."
    ):
        service.generate_structured_tutor_response("Explain force.")


@pytest.mark.parametrize("field", ["topic", "language", "explanation", "speech_text"])
def test_whitespace_required_fields_are_rejected(sarvam_client, field):
    payload = _valid_payload()
    payload[field] = " \t\n "
    _set_completion(sarvam_client, json.dumps(payload))

    with pytest.raises(
        RuntimeError, match="Sarvam response did not match the TutorResponse schema."
    ):
        service.generate_structured_tutor_response("Explain force.")


def test_optional_fields_accept_none(sarvam_client):
    payload = _valid_payload()
    payload["formula"] = None
    payload["worked_example"] = None
    payload["code_example"] = None

    response = _generate(sarvam_client, payload)

    assert response.formula is None
    assert response.worked_example is None
    assert response.code_example is None


def test_preferred_language_is_included_in_request(sarvam_client):
    _generate(sarvam_client, _valid_payload(), preferred_language="Marathi")

    messages = sarvam_client.chat.completions_v2.call_args.kwargs["messages"]
    assert messages[1]["content"].startswith(
        "Preferred response language: Marathi\n\n"
    )


def test_api_failure_message_is_sanitized(sarvam_client, monkeypatch):
    class FakeApiError(Exception):
        pass

    sarvam_client.chat.completions_v2.side_effect = FakeApiError(
        "sensitive provider details"
    )
    monkeypatch.setattr(service, "ApiError", FakeApiError)

    with pytest.raises(RuntimeError) as error:
        service.generate_structured_tutor_response("Explain force.")

    assert str(error.value) == "Sarvam Chat Completions request failed."
    assert "sensitive provider details" not in str(error.value)


def test_empty_student_question_is_rejected(sarvam_client):
    with pytest.raises(ValueError, match="question must not be empty"):
        service.generate_structured_tutor_response(" \t\n ")

    sarvam_client.chat.completions_v2.assert_not_called()
