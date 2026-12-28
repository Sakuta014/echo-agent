"""Mono PCM16LE output at the provider sample rate."""
from collections.abc import AsyncIterator
from typing import Protocol


class TTS(Protocol):
    rate: int

    def stream(self, text: str) -> AsyncIterator[bytes]: ...
