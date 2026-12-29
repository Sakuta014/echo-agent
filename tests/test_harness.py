import asyncio
import unittest

from packages.harness.agent import Agent
from packages.harness.tools import Tool, ToolCall


class AgentTest(unittest.IsolatedAsyncioTestCase):
    async def test_android_steps(self):
        seen = []

        async def read(field):
            seen.append(field)
            return {"app": "calendar", "calendar": "下午三点开会"}[field]

        android = Tool("android_read", "模拟设备读取", {
            "type": "object", "properties": {"field": {"type": "string"}},
            "required": ["field"], "additionalProperties": False,
        }, read)

        async def model(messages, tools):
            self.assertEqual(tools, (android,))
            last = messages[-1]
            if last["role"] == "user":
                yield ToolCall("a", "android_read", '{"field":"app"}')
            elif last["content"] == "calendar":
                self.assertEqual(last["tool_call_id"], "a")
                yield ToolCall("b", "android_read", '{"field":"calendar"}')
            else:
                self.assertEqual(last["tool_call_id"], "b")
                yield last["content"]

        events = [e async for e in Agent(model, [android]).run("日历有什么？")]
        self.assertEqual(seen, ["app", "calendar"])
        self.assertEqual([e.step for e in events if e.kind == "step.start"], [1, 2, 3])
        self.assertEqual([e.text for e in events if e.kind == "text.delta"], ["下午三点开会"])
        self.assertEqual(events[-1].kind, "agent.end")

    async def test_bad_calls_report_errors_to_model(self):
        async def broken():
            raise RuntimeError("private")

        async def model(messages, tools):
            if len(messages) == 1:
                yield ToolCall("a", "missing", "{}")
                yield ToolCall("b", "test", "{")
                yield ToolCall("c", "test", '{"extra":true}')
                yield ToolCall("d", "test", "{}")
            else:
                self.assertEqual([m["tool_call_id"] for m in messages[-4:]], list("abcd"))
                self.assertNotIn("private", str(messages))
                yield "查询失败"

        tool = Tool("test", "", {"type": "object", "additionalProperties": False}, broken)
        events = [e async for e in Agent(model, [tool]).run("test")]
        self.assertEqual(sum(e.kind == "tool.error" for e in events), 4)

    async def test_unsafe_batches_never_execute(self):
        async def execute():
            self.fail("unexpected tool execution")

        async def model(messages, tools):
            yield ToolCall("a", "read", "{}")
            yield ToolCall("a", "read", "{}")

        async def incomplete(messages, tools):
            yield ToolCall("a", "read", "{}")
            raise RuntimeError("stream cut")

        async def endless(messages, tools):
            yield ToolCall("a", "read", "{}")

        for fn, error in [(model, "重复"), (incomplete, "stream cut"), (endless, "上限")]:
            agent = Agent(fn, [Tool("read", "", {}, execute)], max_steps=1)
            with self.assertRaisesRegex(RuntimeError, error):
                async for e in agent.run("test"):
                    self.assertNotEqual(e.kind, "tool.start")

    async def test_cancel_active_tool(self):
        started, stopped = asyncio.Event(), asyncio.Event()

        async def wait():
            started.set()
            try:
                await asyncio.Future()
            finally:
                stopped.set()

        async def model(messages, tools):
            yield ToolCall("a", "wait", "{}")

        async def run():
            async for _ in Agent(model, [Tool("wait", "", {}, wait)]).run("wait"):
                pass

        task = asyncio.create_task(run())
        await asyncio.wait_for(started.wait(), 2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(stopped.is_set())
