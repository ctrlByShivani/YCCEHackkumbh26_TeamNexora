"""Tests for Anuvaad's AI Tutor service.

Offline tests mock Sarvam. To opt in to live calls, set
ANUVAAD_RUN_LIVE_TESTS=1 and select the ``live`` marker explicitly.
"""

import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.app.ai_tutor import service


LIVE_TESTS_ENABLED = os.environ.get("ANUVAAD_RUN_LIVE_TESTS") == "1"
LIVE_TEST_SKIP_REASON = (
    "Set ANUVAAD_RUN_LIVE_TESTS=1 and select the live marker to call Sarvam."
)
TEST_API_KEY = "offline-test-key"


def _mock_sarvam(monkeypatch, answer: str = "Mock tutor answer"):
    client = Mock()
    client.chat.completions_v2.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=answer))]
    )
    client_factory = Mock(return_value=client)
    monkeypatch.setattr(service, "SarvamAI", client_factory)
    monkeypatch.setenv("SARVAM_API_KEY", TEST_API_KEY)
    monkeypatch.setenv("SARVAM_CHAT_MODEL", "sarvam-105b")
    return client, client_factory


def test_basic_stem_question_in_english(monkeypatch):
    client, client_factory = _mock_sarvam(monkeypatch, "Force is a push or pull.")

    answer = service.generate_tutor_response("What is force?")

    assert answer == "Force is a push or pull."
    client_factory.assert_called_once_with(api_subscription_key=TEST_API_KEY)
    messages = client.chat.completions_v2.call_args.kwargs["messages"]
    assert messages[0] == {"role": "system", "content": service.SYSTEM_PROMPT}
    assert messages[1] == {"role": "user", "content": "What is force?"}


def test_physics_question_with_marathi_preference(monkeypatch):
    client, _ = _mock_sarvam(monkeypatch, "मराठीत उत्तर.")

    answer = service.generate_tutor_response(
        "Explain Newton's Second Law.", preferred_language="Marathi"
    )

    assert answer == "मराठीत उत्तर."
    user_message = client.chat.completions_v2.call_args.kwargs["messages"][1]["content"]
    assert user_message.startswith("Preferred response language: Marathi\n\n")
    assert user_message.endswith("Explain Newton's Second Law.")


def test_mathematics_question_with_hindi_preference(monkeypatch):
    client, _ = _mock_sarvam(monkeypatch, "हिंदी में उत्तर।")

    answer = service.generate_tutor_response(
        "Solve 2x + 3 = 7.", preferred_language="Hindi"
    )

    assert answer == "हिंदी में उत्तर।"
    user_message = client.chat.completions_v2.call_args.kwargs["messages"][1]["content"]
    assert user_message.startswith("Preferred response language: Hindi\n\n")
    assert user_message.endswith("Solve 2x + 3 = 7.")


def test_empty_question_is_rejected(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)

    with pytest.raises(ValueError, match="question must not be empty"):
        service.generate_tutor_response(" \t\n ")


def test_missing_api_key_is_reported_without_calling_provider(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    client_factory = Mock()
    monkeypatch.setattr(service, "SarvamAI", client_factory)

    with pytest.raises(RuntimeError, match="SARVAM_API_KEY"):
        service.generate_tutor_response("What is energy?")

    client_factory.assert_not_called()


def test_api_error_is_sanitized(monkeypatch):
    class FakeApiError(Exception):
        pass

    client, _ = _mock_sarvam(monkeypatch)
    client.chat.completions_v2.side_effect = FakeApiError("sensitive provider details")
    monkeypatch.setattr(service, "ApiError", FakeApiError)

    with pytest.raises(RuntimeError) as error:
        service.generate_tutor_response("What is energy?")

    assert str(error.value) == "Sarvam Chat Completions request failed."
    assert "sensitive provider details" not in str(error.value)


def _load_root_env(monkeypatch):
    env_path = Path(__file__).resolve().parents[2] / ".env"
    with env_path.open("r", encoding="utf-8-sig") as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[len("export ") :].lstrip()
            if "=" not in line:
                continue

            name, value = line.split("=", 1)
            name = name.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                value = value[1:-1]
            if name in ("SARVAM_API_KEY", "SARVAM_CHAT_MODEL") and name not in os.environ:
                monkeypatch.setenv(name, value)


def _run_live_question(monkeypatch, question: str, preferred_language: str | None = None):
    try:
        _load_root_env(monkeypatch)
        answer = service.generate_tutor_response(question, preferred_language)
    except Exception:
        print("FAIL")
        pytest.fail("Live Sarvam request failed; sensitive details are suppressed.", pytrace=False)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print(answer)
    print("PASS")
    assert answer.strip()


@pytest.mark.live
@pytest.mark.skipif(not LIVE_TESTS_ENABLED, reason=LIVE_TEST_SKIP_REASON)
def test_live_basic_stem_question_in_english(monkeypatch):
    _run_live_question(monkeypatch, "Explain what force is in simple English.")


@pytest.mark.live
@pytest.mark.skipif(not LIVE_TESTS_ENABLED, reason=LIVE_TEST_SKIP_REASON)
def test_live_physics_question_in_marathi(monkeypatch):
    _run_live_question(
        monkeypatch,
        "Explain Newton's Second Law with one example.",
        preferred_language="Marathi",
    )


@pytest.mark.live
@pytest.mark.skipif(not LIVE_TESTS_ENABLED, reason=LIVE_TEST_SKIP_REASON)
def test_live_mathematics_question_in_hindi(monkeypatch):
    _run_live_question(
        monkeypatch,
        "Solve 2x + 3 = 7 and explain each step.",
        preferred_language="Hindi",
    )
