"""Volcengine Ark chat settings."""
import os

BASE = "https://ark.cn-beijing.volces.com/api/v3"
MODEL = "doubao-seed-2-2-turbo-261215"
TALKER_MODEL = "doubao-seed-2-1-lite-260915"


def api_key():
    return os.getenv("byte_llm")


def options(model):
    return {"thinking": {"type": "disabled"}} if model.startswith("doubao-seed-2") else {}


def stream(http, base, model, key, messages, limit, *, tools=()):
    from ..openai_compatible.client import completion
    return completion(http, base, model, key, messages, limit, tools=tools, **options(model))
