"""In-memory conversation history management for AI Tutor sessions."""


class ConversationContextManager:
    """Keep a bounded, isolated message history for each session."""

    MAX_HISTORY_PAIRS = 10

    def __init__(self) -> None:
        self._sessions: dict[str, list[tuple[str, str]]] = {}

    def create_session(self, session_id: str) -> None:
        """Create an empty session without replacing any existing history."""
        self._validate_session_id(session_id)
        self._sessions.setdefault(session_id, [])

    def add_exchange(
        self, session_id: str, student_message: str, assistant_response: str
    ) -> None:
        """Append one student/assistant pair, keeping only the newest pairs."""
        self._validate_session_id(session_id)
        history = self._sessions.setdefault(session_id, [])
        history.append((student_message, assistant_response))
        if len(history) > self.MAX_HISTORY_PAIRS:
            del history[: len(history) - self.MAX_HISTORY_PAIRS]

    def get_history(self, session_id: str) -> list[dict[str, str]]:
        """Return a copy of a session's history in chronological order."""
        self._validate_session_id(session_id)
        history = self._sessions.get(session_id, [])
        return [
            message
            for student_message, assistant_response in history
            for message in (
                {"role": "user", "content": student_message},
                {"role": "assistant", "content": assistant_response},
            )
        ]

    def clear_session(self, session_id: str) -> None:
        """Clear one session without affecting any other session."""
        self._validate_session_id(session_id)
        self._sessions.pop(session_id, None)

    @staticmethod
    def _validate_session_id(session_id: str) -> None:
        if not session_id or not session_id.strip():
            raise ValueError("session_id must not be empty")
