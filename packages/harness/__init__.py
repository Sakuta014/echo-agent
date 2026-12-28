"""Text-only contract for Echo. No voice or transport dependencies."""
from typing import Protocol


class Reasoner(Protocol):
    async def run(self, session_id: str, instruction: str) -> str: ...


class LoopbackReasoner:
    """Offline diagnostic. Does not call a model or execute instructions."""

    async def run(self, session_id: str, instruction: str) -> str:
        return f"[loopback] {instruction}"
