"""Optional browser regression. PYTHONPATH=. python tests/overlap_browser.py (Playwright + Chromium)."""
import asyncio
import shutil
from unittest.mock import patch

from aiohttp.test_utils import TestServer
from playwright.async_api import async_playwright

from server.app import WEB, create_app
from packages.runtime.tws.think_first import ThinkFirst


# Inject deterministic VAD frames into the real capture/packet/playback path.
FIXTURE = """
active={ctx:new AudioContext(),history:[],round:0,pre:[],speechFrames:0,epoch:0}
await active.ctx.resume()
window.say=code=>{
  for(let i=0;i<10;i++) capture(active,new Int16Array(512).fill(code),1)
  for(let i=0;i<16;i++) capture(active,new Int16Array(512),0)
}
window.call=active
"""


class FakeTTS:
    def warm(self):
        pass

    async def close(self):
        pass


class ASR:
    async def recognize(self, chunks, partial):
        pcm = b"".join([piece async for piece in chunks])
        text = {1:"查天气", 2:"北京", 3:"好的好的", 4:"是", 5:"改成上海", 6:"停", 7:"嗯我懂了"}[pcm[0]]
        await partial(text)
        await asyncio.sleep(.25 if text == "北京" else .05)
        return text

    async def close(self):
        pass


async def main():
    prompts = []
    cancelled = []

    async def reply(self, http, question, emit, tts, send, history):
        prompts.append((question, history))
        try:
            if question == "查天气":
                await asyncio.sleep(.1)
            await emit("reply", text="旧回答")
            await emit("tts", rate=24000)
            await send(bytes(480000))
            await asyncio.Event().wait()
        finally:
            cancelled.append(question)

    with patch("server.app.open_continuous", return_value=ASR()), \
         patch("packages.runtime.coordinator.make_tts", return_value=FakeTTS()), \
         patch("packages.runtime.coordinator.warm_ark"), patch.object(ThinkFirst, "run", reply):
        async with TestServer(create_app()) as server, async_playwright() as p:
            browser = await p.chromium.launch(executable_path=shutil.which("chromium"),
                                              args=["--autoplay-policy=no-user-gesture-required"])
            page = await browser.new_page()
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            await page.route("**/app.js*", lambda route: route.fulfill(
                content_type="text/javascript", body=(WEB/"app.js").read_text() + FIXTURE))
            await page.goto(str(server.make_url("/")))
            await page.wait_for_function("!!window.say")
            await page.evaluate("say(1)")
            await page.wait_for_function("call.turn.question==='查天气'")
            await page.evaluate("say(2)")
            await page.wait_for_function("call.probe && !!call.turn.next && call.ctx.state==='suspended'")
            await page.wait_for_function("call.round===2 && !!call.turn.next")
            assert prompts[1] == ("查天气\n北京", []), prompts
            assert await page.locator("#judgePanel").is_hidden()
            await page.check("#inspectPrompts")
            for code in (3, 4, 7):
                await page.evaluate(f"say({code})")
                await page.wait_for_function("!call.probe && call.ctx.state==='running'")
                assert await page.evaluate("call.round===2 && call.turn.sources.size===1")
                assert cancelled == ["查天气"]
            log = await page.inner_text("#judgeEvents")
            assert "V3EN zh" in log and "嗯我懂了" in log and "打断分数" in log, log
            await page.select_option("#overlapJudge", "rules")
            await page.evaluate("say(5)")
            await page.wait_for_function("call.round===3 && !!call.turn.next")
            assert prompts[2] == ("改成上海", [{"role":"user","content":"查天气\n北京"}])
            assert "纯规则" in await page.inner_text("#judgeEvents")
            await page.uncheck("#inspectPrompts")
            assert await page.locator("#judgeEvents div").count() == 0
            await page.evaluate("say(6)")
            await page.wait_for_function("!call.turn && !call.socket.cancels")
            assert len(prompts) == 3 and len(cancelled) == 3
            assert not errors, errors
            await browser.close()
            print("PASS: merge, backchannels, redirect, stop")


if __name__ == "__main__":
    asyncio.run(main())
