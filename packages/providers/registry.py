"""Resolve vendors separately for each capability and each dialogue role."""
import os

from .breeze import tts as breeze
from .deepseek import llm as deepseek
from .volc import asr as volc_asr, llm as volc
from .openai_compatible import llm as compatible

ASR = {"volc": volc_asr}
TTS = {"breeze": breeze}
LLM = {"volc": volc, "deepseek": deepseek, "openai_compatible": compatible}


def select(kind, registry, default):
    name = os.getenv(f"{kind}_PROVIDER") or default
    if name not in registry:
        raise ValueError(f"未知 {kind} provider，可选值 {', '.join(registry)}")
    return name, registry[name]


def audio_config():
    asr_name, asr = select("ASR", ASR, "volc")
    tts_name, tts = select("TTS", TTS, "breeze")
    return {"asr": asr_name, "tts": tts_name, "voice": tts.voice_id(),
            "ready": {"asr": asr.configured(), "tts": tts.configured()}}


def make_asr(http):
    return select("ASR", ASR, "volc")[1].create(http)


def make_tts(http):
    return select("TTS", TTS, "breeze")[1].create(http)


def _infer(url):
    return next((name for name, provider in LLM.items() if url == provider.BASE), "openai_compatible")


def chat_config():
    explicit = os.getenv("LLM_API_KEY")
    url = (os.getenv("LLM_BASE_URL") or "").rstrip("/")
    default = "deepseek" if deepseek.api_key() and not (explicit or volc.api_key()) else "volc"
    _, provider = select("LLM", LLM, _infer(url) if url else default)
    base = url or provider.BASE
    key = explicit or (provider.api_key() if base == provider.BASE else None)
    return base, os.getenv("LLM_MODEL") or provider.MODEL, key


def role_config(role):
    base, model, key = chat_config()
    url = (os.getenv(f"{role}_BASE_URL") or "").rstrip("/")
    name = os.getenv(f"{role}_PROVIDER")
    _, provider = select(role, LLM, _infer(url or base))
    endpoint = url or (provider.BASE if name else base)
    if endpoint != base or (name and name != _infer(base)):
        key = provider.api_key() if endpoint == provider.BASE else None
        model = provider.MODEL
    return endpoint, os.getenv(f"{role}_MODEL") or model, os.getenv(f"{role}_API_KEY") or key


def stream_chat(http, role, messages, limit):
    base, model, key = role_config(role)
    if not base or not model or not key:
        raise ValueError(f"请检查 {role} 的服务地址、模型和密钥")
    _, provider = select(role, LLM, _infer(base))
    return provider.stream(http, base, model, key, messages, limit)
