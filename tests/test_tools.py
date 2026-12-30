import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from packages.tools import online
from packages.tools.device import Device


class ToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_and_cross_device_reply(self):
        ws = AsyncMock()
        a, b = Device(ws), Device(AsyncMock())
        self.assertFalse(a.tools(["shell", "fs"]))
        task = asyncio.create_task(a.request("calculator", expression="1+1"))
        await asyncio.sleep(0)
        call = ws.send_json.await_args.args[0]
        reply = {"id":call["id"], "ok":True, "result":"2"}
        b.resolve(reply)
        self.assertFalse(task.done())
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        a.resolve(reply)
        self.assertFalse(a.pending)

    async def test_weather(self):
        daily = {"time":["today","tomorrow"], "weather_code":[0,61],
                 "temperature_2m_max":[21,22], "temperature_2m_min":[5,6],
                 "precipitation_probability_max":[0,45]}
        with patch.object(online, "fetch", return_value=json.dumps({"daily":daily})) as fetch:
            result = await online.get_weather(None, "上海市", 1)
            self.assertEqual(json.loads(result)["预报"], "小雨")
            self.assertEqual(fetch.await_count, 1)
        with patch.object(online, "fetch", return_value=b"{}"):
            self.assertIn("未找到", await online.get_weather(None, "不存在的城市"))

    @patch.dict("os.environ", {"TAVILY_API_KEY": ""})
    async def test_search(self):
        data = b"""<rss><channel>
          <item><title>unrelated</title><link>https://other.test/</link></item>
          <item><title>Echo tool</title><link>https://echo.test/</link></item>
          <item><title>Echo</title><link>file:///tmp/file</link></item>
        </channel></rss>"""
        with patch.object(online, "fetch", return_value=data):
            hits = json.loads(await online.web_search(None, "Echo"))
        self.assertEqual([h["url"] for h in hits], ["https://echo.test/"])
