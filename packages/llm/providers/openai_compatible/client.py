"""Common OpenAI-compatible streaming transport."""
import json
from contextvars import ContextVar

import aiohttp

progress = ContextVar("llm_progress", default=None)


def transport_trace():
    trace = aiohttp.TraceConfig()

    async def sent(session, ctx, params):
        if ctx.trace_request_ctx == "llm" and progress.get():
            await progress.get()("sent")

    trace.on_request_headers_sent.append(sent)
    return trace

BASE = MODEL = ""


def api_key():
    return None


def stream(http, base, model, key, messages, limit, *, tools=()):
    return completion(http, base, model, key, messages, limit, tools=tools)


async def completion(http, base, model, key, messages, limit, *, tools=(), **options):
    body = dict(model=model, messages=messages, stream=True, max_tokens=limit, **options)
    if tools:
        body["tools"] = tools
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
        calls = {}
        reason = None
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
            delta = choice.get("delta") or {}
            for part in delta.get("tool_calls") or []:
                index = part.get("index")
                if not tools or type(index) is not int or not 0 <= index < 12:
                    raise RuntimeError("无效的工具调用序号")
                call = calls.setdefault(index, {"id": "", "name": "", "arguments": ""})
                fn = part.get("function") or {}
                call["id"] += part.get("id") or ""
                call["name"] += fn.get("name") or ""
                call["arguments"] += fn.get("arguments") or ""
                if len(call["arguments"]) > 32768:
                    raise RuntimeError("工具参数过长")
            text = delta.get("content")
            if text:
                seen = True
                yield text
            reason = choice.get("finish_reason")
            if reason in ("stop", "length", "tool_calls"):
                # Drain the SSE trailer to EOF so aiohttp can pool this connection.
                finished = True
        if not finished:
            raise RuntimeError(f"LLM 流意外中断")
        if calls or reason == "tool_calls":
            if not calls or reason != "tool_calls" or sorted(calls) != list(range(len(calls))):
                raise RuntimeError("模型工具调用不完整")
            for index in sorted(calls):
                yield calls[index]
        elif not seen:
            raise RuntimeError(f"LLM 未返回有效文本")
