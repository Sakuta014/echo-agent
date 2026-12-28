"""Mono PCM16LE input at 16 kHz."""
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Protocol


class ASR(Protocol):
    async def recognize(self, chunks: AsyncIterator[bytes], partial: Callable[[str], Awaitable[None]]) -> str: ...
