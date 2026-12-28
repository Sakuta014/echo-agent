"""Provider boundary: mono signed PCM16LE, input 16 kHz, output rate set by TTS."""
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Protocol

from .volc import VolcASR
from .breeze import BreezeTTS


class ASR(Protocol):
    async def recognize(self, chunks: AsyncIterator[bytes], partial: Callable[[str], Awaitable[None]]) -> str: ...


class TTS(Protocol):
    rate: int

    def stream(self, text: str) -> AsyncIterator[bytes]: ...


ASR_PROVIDERS = {"volc": VolcASR}
TTS_PROVIDERS = {"breeze": BreezeTTS}


def select(kind, registry, default, http):
    name = os.getenv(f"{kind}_PROVIDER", default)
    if name not in registry:
        raise ValueError(f"未知 {kind} provider，可选值 {', '.join(registry)}")
    return registry[name](http)
