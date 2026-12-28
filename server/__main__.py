import os

from aiohttp import web
from .app import create_app

if __name__ == "__main__":
    web.run_app(create_app(), host=os.getenv("ECHO_HOST", "127.0.0.1"),
                port=8000, handler_cancellation=True)
