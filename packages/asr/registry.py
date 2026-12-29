import os

from packages._selection import select
from .base import ASR
from .providers.volc import client as volc
from .providers.volc.continuous import ContinuousASR

PROVIDERS = {"volc": volc}


def selected_asr():
    return select("ASR", PROVIDERS, "volc")


def make_asr(http) -> ASR:
    _, provider = selected_asr()
    return provider.create(http)


def continuous_enabled():
    return selected_asr()[0] == "volc" and os.getenv("ASR_CONTINUOUS", "1") == "1"


def open_continuous(http):
    if not continuous_enabled():
        return None
    stream = ContinuousASR(http)
    stream.warm()
    return stream
