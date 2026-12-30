"""Opt-in turn-local inspection of model inputs. Never collect HTTP headers or URLs."""
from contextlib import aclosing
from time import monotonic


class PromptTrace:
    def __init__(self, emit):
        self.emit = emit
        self.events = []
        self.start = None
        self.notes = ""

    def ms(self):
        return round((monotonic() - self.start) * 1000)

    def add(self, phase, **fields):
        event = dict(phase=phase, ms=self.ms(), **fields)
        self.events.append(event)
        return event

    async def observe(self, response, stage, model, messages, tools):
        event = self.add(stage, model=model, messages=messages, tools=tools)
        if stage.startswith("talker."):
            event["available_notes"] = self.notes
        async with aclosing(response) as stream:
            await self.emit("prompt_input", event=event)
            async for piece in stream:
                if isinstance(piece, str) and stage == "thinker":
                    self.notes += piece
                if isinstance(piece, str) and piece.strip() and "first_ms" not in event:
                    event["first_ms"] = self.ms()
                yield piece
        event["end_ms"] = self.ms()
