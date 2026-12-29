"""Bridge Alicization's conversation-level handoff to Echo's text reasoner."""
import asyncio
from uuid import uuid4

from alicization.harness.backends.types import (
    BackendCapabilities, BackendEvent, BackendSession, PreflightReport, Receipt,
)
from packages.harness import LoopbackReasoner, Reasoner


class EchoBackend:
    name = "echo"

    def __init__(self, reasoner: Reasoner):
        self.reasoner = reasoner
        self._sessions = set()
        self._jobs = {}
        self._listeners = {}
        self._closed = False

    def capabilities(self):
        return BackendCapabilities(steering="none", permission_forwarding=False)

    async def preflight(self):
        return PreflightReport(self.name, 1, None, {}, [], self.capabilities(), None)

    async def create_session(self, cwd=None):
        if self._closed:
            raise RuntimeError("Backend closed")
        sid = uuid4().hex
        self._sessions.add(sid)
        return BackendSession(sid, self.name, cwd or "")

    def events(self, session=None):
        # Register immediately. The upstream event pump starts on the next tick.
        queue = asyncio.Queue()
        if self._closed:
            raise RuntimeError("Backend closed")
        self._listeners[queue] = getattr(session, "id", session)

        async def read():
            try:
                while (event := await queue.get()) is not None:
                    yield event
            finally:
                self._listeners.pop(queue, None)

        return read()

    def _emit(self, event):
        for queue, sid in self._listeners.items():
            if sid is None or sid == event.session_id:
                queue.put_nowait(event)

    def is_busy(self, session):
        return getattr(session, "id", session) in self._jobs

    async def prompt(self, session, text):
        sid = getattr(session, "id", session)
        if sid not in self._sessions or self._closed:
            return Receipt("rejected", note="Unknown or closed session")
        if self.is_busy(sid):
            return Receipt("rejected", note="This session already has an active job")
        ref = uuid4().hex
        task = asyncio.create_task(self.reasoner.run(sid, text))
        self._jobs[sid] = (ref, task)
        self._emit(BackendEvent("turn_started", self.name, sid, ref))
        task.add_done_callback(lambda t: self._finish(sid, ref, t))
        return Receipt("accepted", ref, sid)

    def _finish(self, sid, ref, task):
        self._jobs.pop(sid)
        if task.cancelled():
            event = BackendEvent("turn_error", self.name, sid, ref, error="cancelled")
        elif (error := task.exception()) is not None:
            event = BackendEvent("turn_error", self.name, sid, ref, error=type(error).__name__)
        else:
            event = BackendEvent("turn_complete", self.name, sid, ref, summary=task.result())
        self._emit(event)

    async def cancel(self, session, job_ref=None):
        job = self._jobs.get(getattr(session, "id", session))
        if not job or (job_ref is not None and job[0] != job_ref):
            return "not_found"
        return "stopping" if job[1].cancel() else "stopped"

    async def respond_permission(self, request_id, decision):
        return "not_found"

    async def close(self):
        self._closed = True
        tasks = [task for _, task in self._jobs.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for queue in self._listeners:
            queue.put_nowait(None)
        self._listeners.clear()
        self._sessions.clear()


class ChatBackend(EchoBackend):
    """Create the HTTP client lazily on the upstream server's event loop."""

    def __init__(self):
        super().__init__(self)
        self.http = None

    async def run(self, session_id, instruction):
        import aiohttp
        from packages.harness.agent import Agent, ChatReasoner
        from packages.llm.agent_model import agent_model

        if self.http is None:
            self.http = aiohttp.ClientSession(
                trust_env=True, timeout=aiohttp.ClientTimeout(total=60, connect=10)
            )
        return await ChatReasoner(Agent(agent_model(self.http))).run(session_id, instruction)

    async def close(self):
        await super().close()
        if self.http is not None:
            await self.http.close()


def create_backend(mode="loopback"):
    if mode == "chat":
        return ChatBackend()
    if mode == "loopback":
        return EchoBackend(LoopbackReasoner())
    raise ValueError("Expected chat or loopback")
