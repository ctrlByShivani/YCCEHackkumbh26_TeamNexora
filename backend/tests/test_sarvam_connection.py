"""Standalone connectivity check for Sarvam Chat Completions."""

from pathlib import Path
import sys


QUESTION = "Explain Newton's Second Law in simple Marathi with one real-world example."


def load_env_file(path: Path) -> dict:
    settings = {}

    with path.open("r", encoding="utf-8-sig") as env_file:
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
            settings[name] = value

    return settings


def main() -> int:
    repository_root = Path(__file__).resolve().parents[2]
    env_path = repository_root / ".env"

    try:
        settings = load_env_file(env_path)
    except FileNotFoundError:
        print("Failure: root .env file was not found.")
        return 1
    except (OSError, UnicodeError):
        print("Failure: could not read the root .env file.")
        return 1

    api_key = settings.get("SARVAM_API_KEY", "").strip()
    model = settings.get("SARVAM_CHAT_MODEL", "").strip()
    missing_settings = []
    if not api_key:
        missing_settings.append("SARVAM_API_KEY")
    if not model:
        missing_settings.append("SARVAM_CHAT_MODEL")
    if missing_settings:
        print("Failure: missing or empty settings in root .env: " + ", ".join(missing_settings))
        return 1

    try:
        import httpx
        from sarvamai import SarvamAI
        from sarvamai.core.api_error import ApiError
    except ModuleNotFoundError as error:
        missing_module = error.name or "unknown"
        if missing_module == "httpx":
            print("Failure: required dependency 'httpx' is missing.")
        else:
            print("Failure: required dependency 'sarvamai' is missing.")
        print("Install the official SDK with: python -m pip install sarvamai")
        return 2

    client = SarvamAI(api_subscription_key=api_key)
    try:
        response = client.chat.completions_v2(
            model=model,
            messages=[{"role": "user", "content": QUESTION}],
        )
    except ApiError as error:
        status_code = getattr(error, "status_code", None)
        if status_code in (401, 403):
            print("Failure: Sarvam authentication failed. Check the API key and account access.")
        elif isinstance(status_code, int):
            print("Failure: Sarvam API returned HTTP {}.".format(status_code))
        else:
            print("Failure: Sarvam API request failed.")
        return 1
    except httpx.RequestError:
        print("Failure: network error while connecting to Sarvam.")
        return 1

    try:
        answer = response.choices[0].message.content
    except (AttributeError, IndexError, TypeError):
        print("Failure: Sarvam returned an unexpected response format.")
        return 1

    if not isinstance(answer, str) or not answer.strip():
        print("Failure: Sarvam returned an empty answer.")
        return 1

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("Generated answer:")
    print(answer.strip())
    print("\nSuccess: Sarvam Chat Completions connectivity test passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
