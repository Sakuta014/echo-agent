"""Per-turn, content-free first-response timings shared by concurrent streams."""
from contextvars import ContextVar
from time import monotonic

current = ContextVar("turn_trace", default=None)
model_role = ContextVar("model_role", default=None)


def mark(name):
    trace = current.get()
    if trace is not None:
        return trace.mark(name)
    return False


class TurnTrace:
    def __init__(self):
        self.times = {}

    def mark(self, name):
        if name in self.times:
            return False
        self.times[name] = monotonic()
        return True

    def snapshot(self):
        start = self.times.get("submit")
        if start is None:
            return {}
        return {name: round((at - start) * 1000, 1) for name, at in self.times.items()}
