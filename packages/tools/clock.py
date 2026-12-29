from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from packages.harness.tools import Tool


async def current_time(timezone):
    try:
        zone = ZoneInfo(timezone)
    except (ValueError, ZoneInfoNotFoundError):
        return "无法识别时区，请提供有效 IANA 时区。"
    return datetime.now(zone).isoformat(timespec="seconds")


CLOCK = Tool(
    "current_time", "查询指定时区当前的日期和时间。",
    {"type": "object", "properties": {
        "timezone": {"type": "string", "description": "IANA 时区，例如 Asia/Shanghai", "maxLength": 80}
    }, "required": ["timezone"], "additionalProperties": False},
    current_time,
)
