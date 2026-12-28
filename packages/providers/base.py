"""Provider boundary: mono signed PCM16LE, input 16 kHz, output rate set by TTS."""
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Protocol



class ASR(Protocol):
    async def recognize(self, chunks: AsyncIterator[bytes], partial: Callable[[str], Awaitable[None]]) -> str: ...


class TTS(Protocol):
    rate: int

    def stream(self, text: str) -> AsyncIterator[bytes]: ...
