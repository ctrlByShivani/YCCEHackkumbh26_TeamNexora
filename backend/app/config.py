from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    livekit_agent_name: str = "anuvad-stem-tutor"

    sarvam_api_key: str = ""
    sarvam_stt_model: str = "saaras:v4"
    sarvam_stt_mode: str = "codemix"
    sarvam_tts_model: str = "bulbul:v4-flash"
    sarvam_tts_speaker_en: str = "aparna_en_edtech"
    sarvam_tts_speaker_hi: str = "ishita_hi_edtech"
    sarvam_tts_speaker_mr: str = "ishita_mr_conversational"
    sarvam_llm_model: str = "sarvam-105b-conversations"

    # Reasoning LLM: "gemini" (low-cost fast Flash-Lite) or "sarvam" (Sarvam 105B)
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_llm_model: str = "gemini-3.5-flash-lite"

    firebase_service_account_path: str = ""
    firebase_service_account_json: str = ""
    firebase_project_id: str = ""

    allow_guest_mode: bool = True
    guest_session_ttl_seconds: int = 900
    rate_limit_per_minute: int = 30

    # Noise cancellation & VAD (DeepFilterNet3 ONNX + Silero VAD)
    noise_cancellation_mode: str = "deepfilternet"
    silero_vad_threshold: float = 0.52
    silero_min_speech_ms: int = 80
    silero_min_silence_ms: int = 320

    # Audio & telemetry privacy defaults (no raw audio retention by default)
    store_raw_audio: bool = False
    log_transcripts: bool = False

    @property
    def use_deepfilternet(self) -> bool:
        return self.noise_cancellation_mode.lower() == "deepfilternet"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def livekit_configured(self) -> bool:
        return bool(self.livekit_url and self.livekit_api_key and self.livekit_api_secret)

    @property
    def sarvam_configured(self) -> bool:
        return bool(self.sarvam_api_key)

    @property
    def firebase_configured(self) -> bool:
        return bool(
            self.firebase_service_account_path
            or self.firebase_service_account_json
            or self.firebase_project_id
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
