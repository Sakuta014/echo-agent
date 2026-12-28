from packages._selection import select
from .base import TTS
from .providers.breeze import client as breeze

PROVIDERS = {"breeze": breeze}


def selected_tts():
    return select("TTS", PROVIDERS, "breeze")


def make_tts(http) -> TTS:
    _, provider = selected_tts()
    return provider.create(http)
