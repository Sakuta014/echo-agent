"""Common OpenAI-compatible streaming transport."""
import json
from contextvars import ContextVar

import aiohttp

from packages.diagnostics import mark, model_role

progress = ContextVar("llm_progress", default=None)


def transport_trace():
    trace = aiohttp.TraceConfig()

    async def reused(session, ctx, params):
        ctx.reused = True

    async def sent(session, ctx, params):
        if ctx.trace_request_ctx == "llm" and progress.get():
            role = model_role.get()
            if role and mark(role + ".sent"):
                mark(role + (".reused" if getattr(ctx, "reused", False) else ".new"))
            await progress.get()("sent")

    trace.on_connection_reuseconn.append(reused)
    trace.on_request_headers_sent.append(sent)
    return trace

BASE = MODEL = ""


def api_key():
    return None


def stream(http, base, model, key, messages, limit):
    return completion(http, base, model, key, messages, limit)


async def completion(http, base, model, key, messages, limit, **options):
    body = dict(model=model, messages=messages, stream=True, max_tokens=limit, **options)
    for attempt in range(3):
        try:
            response = await http.post(
                base + "/chat/completions", json=body, allow_redirects=False,
                headers={"Authorization": f"Bearer {key}"}, trace_request_ctx="llm",
                timeout=aiohttp.ClientTimeout(total=60, connect=3, sock_read=15))
            break
        except aiohttp.ConnectionTimeoutError:
            if attempt == 2:
                raise RuntimeError("模型连接超时，未发出请求") from None
            if progress.get():
                await progress.get()("reconnect")
    async with response:
        response.raise_for_status()
        seen = finished = False
        async for line in response.content:
            if finished or not line.startswith(b"data:"):
                continue
            raw = line[5:].strip()
            if raw == b"[DONE]":
                finished = True
                continue
            choices = json.loads(raw).get("choices")
            if not choices:
                continue
            choice = choices[0]
            text = choice.get("delta", {}).get("content")
            if text:
                seen = True
                yield text
            if choice.get("finish_reason") in ("stop", "length"):
                # Drain the SSE trailer to EOF so aiohttp can pool this connection.
                finished = True
        if not finished:
            raise RuntimeError(f"LLM 流意外中断")
        if not seen:
            raise RuntimeError(f"LLM 未返回有效文本")
