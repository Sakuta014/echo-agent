from packages._selection import select
from .base import ASR
from .providers.volc import client as volc

PROVIDERS = {"volc": volc}


def selected_asr():
    return select("ASR", PROVIDERS, "volc")


def make_asr(http) -> ASR:
    _, provider = selected_asr()
    return provider.create(http)
