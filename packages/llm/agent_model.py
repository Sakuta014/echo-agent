"""Translate between the agent contract and OpenAI-compatible model providers."""
from contextlib import aclosing

from packages.harness.tools import ToolCall
from .registry import stream_chat


def encode(message):
    if "calls" not in message:
        return message
    return {"role": "assistant", "content": message["content"] or None,
            "tool_calls": [{"id": c.id, "type": "function",
                            "function": {"name": c.name, "arguments": c.arguments}}
                           for c in message["calls"]]}


def agent_model(http, trace=None):
    async def stream(messages, tools):
        schemas = [{"type": "function", "function": {
            "name": t.name, "description": t.description, "parameters": t.parameters,
        }} for t in tools]
        response = stream_chat(http, "HARNESS", [encode(m) for m in messages], 768,
                               tools=schemas, trace=trace, stage='thinker')
        async with aclosing(response) as chunks:
            async for chunk in chunks:
                yield chunk if isinstance(chunk, str) else ToolCall(**chunk)
    return stream
