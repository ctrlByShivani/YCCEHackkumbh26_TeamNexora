"""Structured response models for Anuvaad's AI Tutor."""

from pydantic import BaseModel, Field, field_validator


class TutorResponse(BaseModel):
    """A structured educational answer for display and future speech output."""

    topic: str = Field(description="The STEM topic or concept being explained.")
    language: str = Field(description="The language used for the response.")
    explanation: str = Field(description="The main educational explanation.")
    key_points: list[str] = Field(
        description="Important facts or ideas the student should remember."
    )
    formula: str | None = Field(
        default=None,
        description="A relevant formula, when the topic or answer requires one.",
    )
    worked_example: str | None = Field(
        default=None,
        description="A step-by-step numerical example, when applicable.",
    )
    code_example: str | None = Field(
        default=None,
        description="A programming example, when applicable.",
    )
    speech_text: str = Field(
        description="Clean, natural-language text intended for text-to-speech."
    )

    @field_validator("topic", "language", "explanation", "speech_text")
    @classmethod
    def required_text_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty or whitespace only")
        return value.strip()
