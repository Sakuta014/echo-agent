"""Tools are supplied by the application. No device or network access by default."""
import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from jsonschema import Draft202012Validator


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict
    execute: Callable[..., Awaitable[str]]


class ToolRegistry:
    def __init__(self, tools):
        self.tools = {}
        for tool in tools:
            if tool.name in self.tools:
                raise ValueError(f"重复工具 {tool.name}")
            Draft202012Validator.check_schema(tool.parameters)
            self.tools[tool.name] = tool

    async def invoke(self, call):
        tool = self.tools.get(call.name)
        if tool is None:
            return False, "工具未注册"
        try:
            args = json.loads(call.arguments)
        except (ValueError, RecursionError):
            return False, "工具参数不是有效 JSON"
        if not isinstance(args, dict) or not Draft202012Validator(tool.parameters).is_valid(args):
            return False, "工具参数不符合声明，请检查参数"
        try:
            async with asyncio.timeout(10):
                result = await tool.execute(**args)
            if not isinstance(result, str):
                raise TypeError()
            return True, result
        except TimeoutError:
            return False, "工具执行超时，结果未知"
        except Exception:
            # Never feed raw exceptions or credentials to the model.
            return False, "工具执行失败"
