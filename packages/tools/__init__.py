"""Compose available tools outside the agent core."""
import os

from .clock import CLOCK
from .online import online_tools


def tools_enabled():
    # HARNESS_CLOCK=0 used to be the opt-out for models without tool support.
    return os.getenv("HARNESS_TOOLS", os.getenv("HARNESS_CLOCK", "1")) == "1"


def server_tools(http):
    if not tools_enabled():
        return ()
    tools = (CLOCK,) if os.getenv("HARNESS_CLOCK", "1") == "1" else ()
    if os.getenv("HARNESS_ONLINE", "1") == "1":
        tools += online_tools(http)
    return tools
