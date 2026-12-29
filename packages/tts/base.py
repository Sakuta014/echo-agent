"""Mono PCM16LE output at the provider sample rate."""
from collections.abc import AsyncIterator
from typing import Protocol


class TTS(Protocol):
    rate: int

    def warm(self) -> None: ...

    async def close(self) -> None: ...

    def stream(self, text: str) -> AsyncIterator[bytes]: ...

    def stream_input(self, chunks: AsyncIterator[str]) -> AsyncIterator[bytes]: ...
