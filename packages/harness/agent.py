"""A run owns its messages. Model selection and presentation live in the caller."""
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass

from .tools import Tool, ToolCall, ToolRegistry

Model = Callable[[list[dict], Sequence[Tool]], AsyncGenerator[str | ToolCall, None]]


@dataclass(frozen=True)
class Event:
    kind: str
    step: int
    text: str = ""
    call: ToolCall | None = None


class Agent:
    def __init__(self, model: Model, tools=(), *, max_steps=6):
        if max_steps < 1:
            raise ValueError("max_steps must be positive")
        self.model = model
        self.registry = ToolRegistry(tools)
        self.max_steps = max_steps

    async def run(self, question, history=(), *, system=""):
        messages = [{"role": "system", "content": system}] if system else []
        messages.extend(history)
        messages.append({"role": "user", "content": question})
        tools = tuple(self.registry.tools.values())
        seen = set()
        for step in range(1, self.max_steps + 1):
            yield Event("step.start", step)
            calls, parts = [], []
            async with aclosing(self.model(messages.copy(), tools)) as stream:
                async for piece in stream:
                    if isinstance(piece, ToolCall):
                        if not piece.id or not piece.name or piece.id in seen:
                            raise RuntimeError("工具调用标识缺失或重复")
                        seen.add(piece.id)
                        calls.append(piece)
                    else:
                        parts.append(piece)
                        yield Event("text.delta", step, piece)
            if not calls:
                if not "".join(parts).strip():
                    raise RuntimeError("模型未返回有效回答")
                yield Event("step.end", step)
                yield Event("agent.end", step)
                return
            # Never act on partial streams, or execute a call we cannot follow up.
            if step == self.max_steps or len(seen) > 12:
                raise RuntimeError("已达到工具调用或模型步数上限")
            messages.append({"role": "assistant", "content": "".join(parts), "calls": calls})
            for call in calls:
                yield Event("tool.start", step, call=call)
                ok, text = await self.registry.invoke(call)
                messages.append({"role": "tool", "tool_call_id": call.id,
                                 "content": text if ok else "错误：" + text})
                yield Event("tool.end" if ok else "tool.error", step, text, call)
            yield Event("step.end", step)


class ChatReasoner:
    """Text-only background handoff for the upstream HarnessRuntime."""

    def __init__(self, agent: Agent):
        self.agent = agent

    async def run(self, session_id, instruction):
        return "".join([event.text async for event in self.agent.run(instruction)
                        if event.kind == "text.delta"])
