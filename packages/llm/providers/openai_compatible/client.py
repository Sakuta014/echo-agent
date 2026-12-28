"""Common OpenAI-compatible streaming transport."""
import json

BASE = MODEL = ""


def api_key():
    return None


def stream(http, base, model, key, messages, limit):
    return completion(http, base, model, key, messages, limit)


async def completion(http, base, model, key, messages, limit, **options):
    body = dict(model=model, messages=messages, stream=True, max_tokens=limit, **options)
    async with http.post(base + "/chat/completions", json=body, allow_redirects=False,
                         headers={"Authorization": f"Bearer {key}"}) as response:
        response.raise_for_status()
        seen = False
        async for line in response.content:
            if not line.startswith(b"data:"):
                continue
            raw = line[5:].strip()
            if raw == b"[DONE]":
                break
            choices = json.loads(raw).get("choices")
            if not choices:
                continue
            choice = choices[0]
            text = choice.get("delta", {}).get("content")
            if text:
                seen = True
                yield text
            if choice.get("finish_reason") in ("stop", "length"):
                break
        else:
            raise RuntimeError(f"LLM 流意外中断")
        if not seen:
            raise RuntimeError(f"LLM 未返回有效文本")
