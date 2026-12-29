"""One request broker per WebSocket. Device capabilities are negotiated per turn."""
import asyncio
from functools import partial
from uuid import uuid4

from packages.harness.tools import Tool

DEVICE = {
    "calculator": ("expression", 160, "计算普通四则算式，支持括号、^ 整数次幂。百分比转换为 /100。"),
    "memory_search": ("query", 100, "查询用户主动保存的本机记忆，使用简短关键词，多个用空格分开。"),
}


class Device:
    def __init__(self, ws):
        self.ws = ws
        self.pending = {}

    def tools(self, names):
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise ValueError("无效设备能力")
        return tuple(Tool(name, description, {
            "type": "object", "required": [arg], "additionalProperties": False,
            "properties": {arg: {"type": "string", "minLength": 1, "maxLength": limit}},
        }, partial(self.request, name)) for name, (arg, limit, description) in DEVICE.items()
                     if name in names)

    async def request(self, name, **arguments):
        request_id = uuid4().hex
        future = asyncio.get_running_loop().create_future()
        self.pending[request_id] = future
        try:
            await self.ws.send_json({"type": "device.call", "id": request_id,
                                     "name": name, "arguments": arguments})
            async with asyncio.timeout(5):
                return await future
        finally:
            self.pending.pop(request_id, None)

    def resolve(self, message):
        key = message.get("id")
        future = self.pending.get(key) if isinstance(key, str) else None
        if not future or future.done():
            return  # Late or duplicate response from an interrupted turn.
        result = message.get("result")
        if message.get("ok") is True and isinstance(result, str) and 0 < len(result) <= 2048:
            future.set_result(result)
        else:
            future.set_exception(RuntimeError("设备未能执行工具"))
