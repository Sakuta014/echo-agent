import os

BASE = "https://api.deepseek.com"
MODEL = "deepseek-flash"


def api_key():
    return os.getenv("DEEPSEEK_API_KEY")


def options(model):
    return {}


def stream(http, base, model, key, messages, limit, *, tools=()):
    from ..openai_compatible.client import completion
    return completion(http, base, model, key, messages, limit, tools=tools, **options(model))
