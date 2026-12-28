import asyncio
import unittest
from pathlib import Path

import yaml
from alicization.harness.backends.types import BackendAdaptor
from alicization.harness.runtime import HarnessRuntime, build_backend
from integrations.alicization.backend import EchoBackend


class BackendTest(unittest.IsolatedAsyncioTestCase):
    async def test_handoff(self):
        cfg = yaml.safe_load(Path(__file__).with_name("loopback.yaml").read_text())
        harness = cfg["controller"]["harness"]
        backend, close = build_backend(harness)
        self.addAsyncCleanup(close)
        self.assertIsInstance(backend, BackendAdaptor)
        runtime = HarnessRuntime(harness, backend=backend)
        self.addAsyncCleanup(runtime.close)
        tid = runtime.ledger.create("handoff", "测试")
        await runtime.run_handoff(tid, "你好")
        task = runtime.ledger.get(tid)
        async with asyncio.timeout(2):
            while not task.done:
                await asyncio.sleep(0.01)
        self.assertEqual((task.status, task.summary), ("completed", "[loopback] 你好"))

    async def test_cancel_before_start_and_session_isolation(self):
        backend, close = build_backend({"backend": {"factory": "integrations.alicization.backend:create_backend"}})
        self.addAsyncCleanup(close)
        a, b = await backend.create_session(), await backend.create_session()
        events = backend.events(a)
        await backend.prompt(b, "private")
        receipt = await backend.prompt(a, "stop")
        self.assertEqual((await backend.prompt(a, "busy")).status, "rejected")
        self.assertEqual(await backend.cancel(b, receipt.job_ref), "not_found")
        self.assertEqual(await backend.cancel(a.id, receipt.job_ref), "stopping")
        async with asyncio.timeout(2):
            self.assertEqual((await anext(events)).job_ref, receipt.job_ref)
            self.assertEqual((await anext(events)).error, "cancelled")
        self.assertFalse(backend.is_busy(a))

    async def test_failure(self):
        class Broken:
            async def run(self, session_id, instruction):
                raise ValueError("sensitive")

        backend = EchoBackend(Broken())
        self.addAsyncCleanup(backend.close)
        session = await backend.create_session()
        events = backend.events(session)
        await backend.prompt(session, "error")
        async with asyncio.timeout(2):
            await anext(events)
            self.assertEqual((await anext(events)).error, "ValueError")

    async def test_chat_factory(self):
        from unittest.mock import patch
        cfg = {"backend": {"factory": "integrations.alicization.backend:create_backend",
                           "kwargs": {"mode": "chat"}}}
        backend, close = build_backend(cfg)
        self.addAsyncCleanup(close)
        session = await backend.create_session()
        events = backend.events(session)
        with patch("packages.echo_harness.chat.ChatReasoner.run", return_value="回答") as chat:
            await backend.prompt(session, "问题")
            async with asyncio.timeout(2):
                await anext(events)
                self.assertEqual((await anext(events)).summary, "回答")
            chat.assert_awaited_once_with(session.id, "问题")
