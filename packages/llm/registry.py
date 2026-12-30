import os

from packages._selection import select
from .providers.deepseek import client as deepseek
from .providers.openai_compatible import client as compatible
from .providers.volc import client as volc

LLM = {"volc": volc, "deepseek": deepseek, "openai_compatible": compatible}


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
    if role == "TALKER" and provider is volc and endpoint == volc.BASE:
        model = volc.TALKER_MODEL
    return endpoint, os.getenv(f"{role}_MODEL") or model, os.getenv(f"{role}_API_KEY") or key


def stream_chat(http, role, messages, limit, *, tools=(), trace=None, stage=None):
    base, model, key = role_config(role)
    if not base or not model or not key:
        raise ValueError(f"请检查 {role} 的服务地址、模型和密钥")
    _, provider = select(role, LLM, _infer(base))
    response = provider.stream(http, base, model, key, messages, limit, tools=tools)
    return trace.observe(response, stage, model, messages, tools) if trace else response
