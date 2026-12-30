"""Local protocol doubles exercise the real adapters without sending data to providers."""
import asyncio
import gzip
import json
import os
import struct
from unittest.mock import patch

from aiohttp import web, WSMsgType
from aiohttp.test_utils import AioHTTPTestCase, TestServer

from packages.llm.providers.volc.client import BASE as ARK_BASE, MODEL as ARK_MODEL
from packages.llm.registry import chat_config, role_config
from server.app import create_app
from packages.tts.providers.breeze import client as breeze
from packages.asr.providers.volc import client as volc


def result(text, final, **fields):
    payload = gzip.compress(json.dumps({"result": {"text": text, **fields}}).encode())
    return struct.pack(">BBBBiI", 17, 147 if final else 145, 17, 0,
                       -2 if final else 1, len(payload)) + payload


def sse(text):
    return "data: " + json.dumps({"choices":[{"delta":{"content":text}}]}) + "\n\n"


def doubles(log, release=None, connections=None):
    async def asr(request):
        assert request.headers["X-Api-Key"] == "fake-asr"
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        cfg = await ws.receive_bytes()
        assert cfg[:4] == bytes.fromhex("11101100")
        config = json.loads(gzip.decompress(cfg[8:]))
        assert config["audio"]["rate"] == 16000
        continuous = config["request"].get("show_utterances")
        if continuous:
            assert config["request"]["enable_nonstream"]
            assert config["request"]["end_window_size"] == 500
            log.append(("open", request.headers["X-Api-Connect-Id"]))
        position = 0
        sentences = []
        async for msg in ws:
            if msg.type != WSMsgType.BINARY:
                break
            data = msg.data
            assert len(data)-8 == int.from_bytes(data[4:8], "big")
            pcm = gzip.decompress(data[8:])
            if data[1] == 0x22:
                if continuous:
                    log.append(("end", position))
                    break
                await ws.send_bytes(result("你好", True))
                break
            if continuous:
                position += len(pcm)//32
                if not any(pcm):
                    continue
                code = pcm[0]
                if code == 3 and not any(k == "dropped" for k, _ in log):
                    log.append(("dropped", position))
                    await ws.close()
                    break
                if code == 4:
                    continue
                word = {1:"你好", 2:"再见", 3:"恢复", 5:"测试追加",
                        6:"好的好的", 7:"上海", 8:"别说了"}[code]
                segment = dict(text=word, end_time=position, definite=False)
                await ws.send_bytes(result("", False, utterances=sentences+[segment]))
                segment["definite"] = True
                sentences.append(segment)
                await ws.send_bytes(result("", False, utterances=sentences+[segment]))
                continue
            log.append(("asr", len(pcm)))
            await ws.send_bytes(result("你", False))
        return ws

    async def llm(request):
        assert request.headers["Authorization"] == "Bearer fake-llm"
        body = await request.json()
        assert body["stream"]
        role = body["model"]
        if len(body["messages"]) > 2:
            log.append(("history", role, body["messages"][1:-1]))
        text = body["messages"][-1]["content"]
        if role == "talker":
            assert "tools" not in body
            payload = json.loads(text)
            log.append((role, payload["回答要点"]))
            if not payload["回答要点"] and "思考刚开始" in body["messages"][0]["content"]:
                text = "下雨了。" if payload["问题"] == "测试并行" else "我来听听你的想法。"
                return web.Response(content_type="text/event-stream",
                                    text=sse(text[:2])+sse(text[2:])+"data: [DONE]\n\n")
            if payload["问题"] == "测试追加":
                response = web.StreamResponse(headers={"Content-Type":"text/event-stream"})
                await response.prepare(request)
                await response.write(sse("<think>隐藏</think>这是第一段").encode())
                await asyncio.wait_for(release.wait(), 4)
                await response.write((sse("接着说。")+"data: [DONE]\n\n").encode())
                return response
            if payload["问题"] == "测试并行":
                answer = "第二步，检查播放结果。" if payload["已说"] else "第一步，先验证声音。"
                log.append(("prefix", payload["已说"]))
            else:
                answer = "听到了。"
        else:
            log.append(("llm", text))
            if text in ("测试设备", "测试混合"):
                mixed = text == "测试混合"
                names = [t["function"]["name"] for t in body["tools"]]
                assert "calculator" in names and "memory_search" in names
                assert "not_registered" not in names
                if mixed:
                    assert "current_time" in names
                    assert "web_search" not in names and "get_weather" not in names
                calls = [{"index": i, "id": f"dev{i}", "type": "function",
                          "function": {"name": name, "arguments": json.dumps(args)}}
                         for i, (name, args) in enumerate(([("current_time", {"timezone":"UTC"})] if mixed else []) + [
                             ("calculator", {"expression": "6*7"}),
                             ("memory_search", {"query": "咖啡"}),
                         ])]
                chunk = {"choices": [{"delta": {"tool_calls": calls}, "finish_reason": "tool_calls"}]}
                return web.Response(content_type="text/event-stream",
                                    text="data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n\n")
            if body["messages"][-1].get("tool_call_id") in ("dev1", "dev2"):
                if body["messages"][-1]["tool_call_id"] == "dev2":
                    assert body["messages"][-3]["content"].endswith("+00:00")
                assert [m["content"] for m in body["messages"][-2:]] == ["42", "咖啡不加糖"]
                return web.Response(content_type="text/event-stream", text=sse("已查询。")+"data: [DONE]\n\n")
            if text in ("北京几点", "截断工具"):
                assert body["tools"][0]["function"]["name"] == "current_time"
                chunks = [
                    {"delta": {"tool_calls": [{"index": 0, "id": "call_1", "type": "function",
                        "function": {"name": "current_time", "arguments": '{"timezone":"Asia/'}}]}},
                    {"delta": {"tool_calls": [{"index": 0, "function": {"arguments": 'Shanghai"}'}}]}},
                    {"delta": {}, "finish_reason": "tool_calls" if text == "北京几点" else "length"},
                ]
                data = "".join("data: " + json.dumps({"choices":[c]}) + "\n\n" for c in chunks)
                return web.Response(content_type="text/event-stream", text=data+"data: [DONE]\n\n")
            if body["messages"][-1]["role"] == "tool":
                call = body["messages"][-2]["tool_calls"][0]
                assert call["id"] == body["messages"][-1]["tool_call_id"] == "call_1"
                assert json.loads(call["function"]["arguments"]) == {"timezone": "Asia/Shanghai"}
                assert text.endswith("+08:00")
                return web.Response(content_type="text/event-stream", text=sse("已查时间。")+"data: [DONE]\n\n")
            if text == "测试并行":
                response = web.StreamResponse(headers={"Content-Type":"text/event-stream"})
                await response.prepare(request)
                await response.write(sse("第一步是验证声音是否正常。").encode())
                await asyncio.wait_for(release.wait(), 6)
                await response.write((sse("第二步是检查播放结果。")+"data: [DONE]\n\n").encode())
                return response
            if text == "你好" and ("opener_test", True) in log:
                await asyncio.wait_for(release.wait(), 3)
            answer = "简短问候。"
        return web.Response(content_type="text/event-stream", text=sse(answer)+"data: [DONE]\n\n")

    async def tts(request):
        if request.headers["xi-api-key"] == "rejected":
            raise web.HTTPUnauthorized()
        assert request.headers["xi-api-key"] == "fake-tts"
        assert request.query["model_id"] == "breeze-tts-2.6"
        connections.append(request.transport)
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"type":"session.ready"})
        async for msg in ws:
            start = msg.json()
            assert start["type"] == "turn.start"
            turn = start["turn_id"]
            await ws.send_json({"type":"turn.started", "turn_id":turn})
            parts = []
            async for item in ws:
                body = item.json()
                assert body["turn_id"] == turn
                if body["type"] == "turn.end":
                    break
                assert body["type"] == "text.append"
                parts.append(body["text"])
                await ws.send_bytes(bytes(101))
                await asyncio.sleep(.01)
                await ws.send_bytes(bytes(9499))
            else:
                return ws
            log.append(("tts", "".join(parts)))
            await ws.send_json({"type":"turn.done", "turn_id":turn})
            await ws.send_json({"type":"usage.committed", "turn_id":turn})
        return ws

    app = web.Application()
    app.add_routes([web.get("/asr", asr), web.post("/chat/completions", llm),
                    web.get("/tts/{voice}/stream-input-bidi", tts)])
    return app


class VoiceTest(AioHTTPTestCase):
    async def get_application(self):
        self.log = []
        self.release = asyncio.Event()
        self.connections = []
        remote = TestServer(doubles(self.log, self.release, self.connections))
        await remote.start_server()
        self.addAsyncCleanup(remote.close)
        self.enterContext(patch.object(volc, "URL", str(remote.make_url("/asr").with_scheme("ws"))))
        self.enterContext(patch.object(breeze, "URL", str(remote.make_url("/tts"))))
        self.enterContext(patch.dict(os.environ, {
            "VOLC_API_KEY":"fake-asr", "TTS":"fake-tts", "LLM_API_KEY":"fake-llm",
            "LLM_MODEL":"harness", "TALKER_MODEL":"talker", "LLM_BASE_URL":str(remote.make_url("/")), "ASR_PROVIDER":"volc", "TTS_PROVIDER":"breeze",
            "NO_PROXY":"127.0.0.1,localhost",
        }, clear=True))
        self.smart = self.enterContext(patch("server.app.smart_turn.load")).return_value
        self.smart.score.return_value = .2
        return create_app()

    async def test_offline_mixed_tools(self):
        os.environ["HARNESS_ONLINE"] = "0"
        await self.check_devices("测试混合")

    async def test_device_calls_roundtrip(self):
        await self.check_devices("测试设备")

    async def check_devices(self, prompt):
        stages = []
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode": "text", "text": prompt,
                                "device_tools": ["calculator", "memory_search", "not_registered"]})
            names = []
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                e = msg.json()
                self.assertNotEqual(e["type"], "error")
                if e["type"] == "device.call":
                    names.append(e["name"])
                    result = {"calculator": "42", "memory_search": "咖啡不加糖"}[e["name"]]
                    await ws.send_json({"type":"device.result", "id":"old", "ok":True, "result":"bad"})
                    await ws.send_json({"type":"device.result", "id":e["id"], "ok":True, "result":result})
                if e["type"] == "tool":
                    if e["phase"] == "tool.end":
                        stages.append(e["location"])
                    self.assertGreaterEqual(e["ms"], 0)
            self.assertEqual(names, ["calculator", "memory_search"])
            self.assertEqual(stages, (["server"] if prompt == "测试混合" else []) + ["device", "device"])
            self.assertIn(("talker", "已查询。"), self.log)

    async def test_streamed_clock_via_think_first(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"text", "text":"北京几点"})
            events = [msg.json() async for msg in ws if msg.type == WSMsgType.TEXT]
        self.assertEqual(events[-1]["type"], "done")
        tools = [e for e in events if e["type"] == "tool"]
        self.assertEqual([e["phase"] for e in tools], ["tool.start", "tool.end"])
        self.assertNotIn("Shanghai", str(events))
        self.assertIn(("talker", "已查时间。"), self.log)
        self.assertIn(("tts", "听到了。"), self.log)

    async def test_prompt_inspection_includes_tool_result_only_in_thinker(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"text", "text":"北京几点", "history":[["你好","你好呀"]],
                                "inspect_prompts":True, "serial":True})
            events = [msg.json() async for msg in ws if msg.type == WSMsgType.TEXT]
        self.assertNotIn("fake-llm", str(events))
        inputs = [e["event"] for e in events if e["type"] == "prompt_input"]
        self.assertEqual([e["phase"] for e in inputs], ["thinker", "thinker", "talker.final"])
        self.assertEqual(inputs[1]["messages"][-1]["role"], "tool")
        self.assertIn("Shanghai", str(inputs[1]))
        self.assertNotIn("Shanghai", str(inputs[2]))
        self.assertFalse(inputs[2]["tools"])
        self.assertEqual(inputs[2]["messages"][2]["content"], "你好呀")
        self.assertEqual(json.loads(inputs[2]["messages"][-1]["content"])["回答要点"], "已查时间。")
        self.assertEqual(events[-2]["type"], "prompt_trace")
        self.assertTrue(events[-2]["serial"])
        self.assertEqual(events[-2]["reply"], "听到了。")

    async def test_serial_waits_for_all_notes(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"text", "text":"测试并行", "first_segment":"speak_first", "serial":True, "inspect_prompts":True})
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                event = msg.json()
                if event["type"] == "latency" and event["role"] == "harness":
                    self.release.set()
                if event["type"] == "prompt_trace":
                    phases = [e["phase"] for e in event["events"]]
                    self.assertNotIn("talker.think", phases)
                    self.assertNotIn("talker.opener", phases)
                    self.assertLess(phases.index("thinker.done"), phases.index("talker.final"))
                    return
            self.fail("missing prompt trace")

    async def test_reject_truncated_call(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"text", "text":"截断工具"})
            events = [msg.json() async for msg in ws if msg.type == WSMsgType.TEXT]
        self.assertEqual(events[-1]["type"], "error")
        self.assertFalse(any(e["type"] == "tool" for e in events))

    async def test_disable_continuous(self):
        os.environ["ASR_CONTINUOUS"] = "0"
        self.assertFalse((await (await self.client.get("/api/config")).json())["continuous"])
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn?persistent=1&continuous=1") as ws:
            await ws.send_json({"mode":"voice"})
            await ws.send_bytes(bytes(5120))
            await ws.send_str("stop")
            async for msg in ws:
                if msg.type == WSMsgType.TEXT and msg.json()["type"] == "done":
                    break
        self.assertIn(("asr", 5120), self.log)
        self.assertFalse(any(k == "open" for k, _ in self.log))

    async def test_cancel_recording_discards_unsubmitted_audio(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn?persistent=1&continuous=1") as ws:
            await ws.send_json({"mode":"voice"})
            await ws.send_bytes(bytes([1])*5120)
            while (await ws.receive_json())["type"] != "partial":
                pass
            await ws.send_json({"type":"cancel"})
            while (await ws.receive_json())["type"] != "cancelled":
                pass
            await ws.send_json({"mode":"voice"})
            await ws.send_bytes(bytes([2])*5120)
            await ws.send_str("stop")
            async for msg in ws:
                if msg.type == WSMsgType.TEXT and msg.json()["type"] == "done":
                    break
        self.assertEqual([t for k,t in self.log if k == "llm"], ["再见"])

    def test_overlap_decisions(self):
        from integrations.alicization.overlap import classify
        for text in ("是。", "好的，好的。", "嗯嗯", "对对对", "是的", "我在听"):
            self.assertEqual(classify(text)[0], "backchannel", text)
        for text in ("好的，改成上海", "是北京吗", "上海", "不是", "停，查上海", "是？", "停车场在哪"):
            self.assertEqual(classify(text)[0], "speech", text)
        for text in ("停", "别说了", "算了"):
            self.assertEqual(classify(text)[0], "stop", text)

    async def test_overlap_reuses_asr_and_does_not_run_another_model(self):
        async with asyncio.timeout(6), self.client.ws_connect("/api/turn?persistent=1&continuous=1") as ws:
            await ws.send_json({"mode":"voice"})
            await ws.send_bytes(bytes([5])*5120)
            await ws.send_str("stop")
            for code, decision in [(6, "backchannel"), (7, "speech"), (8, "stop")]:
                await ws.send_json({"type":"overlap"})
                await ws.send_bytes(bytes([code])*5120)
                await ws.send_str("stop")
                async for msg in ws:
                    if msg.type == WSMsgType.BINARY:
                        await ws.send_json({"type":"playback", "samples":0})
                        continue
                    event = msg.json()
                    self.assertNotIn(event["type"], ("error", "done"))
                    if event["type"] == "overlap.final":
                        self.assertEqual(event["decision"], decision)
                        break
                else:
                    self.fail("missing overlap decision")
            self.release.set()
            async for msg in ws:
                if msg.type == WSMsgType.TEXT and msg.json()["type"] == "done":
                    break
        self.assertEqual([x[1] for x in self.log if x[0] == "llm"], ["测试追加"])
        self.assertEqual(sum(x[0] == "open" for x in self.log), 1)

    async def test_smart_turn_checks_do_not_submit_or_consume_asr(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn?persistent=1&continuous=1") as ws:
            await ws.send_json({"mode":"voice"})
            await ws.send_bytes(bytes([1])*5120)
            await ws.send_json({"type":"endpoint.check","id":11})
            while True:
                msg = await ws.receive_json()
                self.assertNotIn(msg["type"], ("transcript", "llm", "error"))
                if msg["type"] == "endpoint.score":
                    self.assertEqual(msg["id"], 11)
                    self.assertEqual(msg["score"], .2)
                    break
            await ws.send_bytes(bytes([2])*5120)
            await ws.send_json({"type":"endpoint.stop","silence_ms":128})
            while True:
                msg = await ws.receive_json()
                if msg["type"] == "transcript":
                    self.assertEqual(msg["text"], "你好再见")
                    break
                self.assertNotEqual(msg["type"], "error")

    async def test_continuous_boundaries(self):
        async with asyncio.timeout(6), self.client.ws_connect("/api/turn?persistent=1&continuous=1") as ws:
            for codes, expected in [([1, 2], "你好再见"), ([1], "你好"), ([1], "你好")]:
                await ws.send_json({"mode":"voice"})
                for code in codes:
                    await ws.send_bytes(bytes([code])*5120)
                await ws.send_str("stop")
                texts = []
                async for msg in ws:
                    if msg.type == WSMsgType.TEXT:
                        e = msg.json()
                        self.assertNotEqual(e["type"], "error")
                        if e["type"] == "transcript":
                            texts.append(e["text"])
                        if e["type"] == "done":
                            break
                self.assertEqual(texts, [expected])
            self.assertEqual(sum(k == "open" for k, _ in self.log), 1)
            self.assertFalse(any(k == "end" for k, _ in self.log))
        async with asyncio.timeout(2):
            while not any(k == "end" for k, _ in self.log):
                await asyncio.sleep(.01)

    async def test_continuous_replay_on_disconnect(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn?persistent=1&continuous=1") as ws:
            await ws.send_json({"mode":"voice"})
            await ws.send_bytes(bytes([3])*5120)
            await ws.send_str("stop")
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    e = msg.json()
                    self.assertNotEqual(e["type"], "error")
                    if e["type"] == "done":
                        break
        self.assertEqual(sum(k == "open" for k, _ in self.log), 2)
        self.assertEqual([t for k, t in self.log if k == "llm"], ["恢复"])

    async def test_continuous_interrupt_playback(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn?persistent=1&continuous=1") as ws:
            await ws.send_json({"mode":"voice"})
            await ws.send_bytes(bytes([5])*5120)
            await ws.send_str("stop")
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    break
                self.assertNotEqual(msg.json()["type"], "error")
            await ws.send_json({"type":"cancel"})
            async for msg in ws:
                if msg.type == WSMsgType.TEXT and msg.json()["type"] == "cancelled":
                    break
            self.release.set()
            await ws.send_json({"mode":"voice"})
            await ws.send_bytes(bytes([2])*5120)
            await ws.send_str("stop")
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    e = msg.json()
                    self.assertNotEqual(e["type"], "error")
                    if e["type"] == "done":
                        break
        self.assertEqual(sum(k == "open" for k, _ in self.log), 1)
        self.assertEqual([t for k,t in self.log if k == "llm"], ["测试追加", "再见"])

    @patch("packages.asr.providers.volc.continuous.SETTLE_TIMEOUT", .15)
    async def test_continuous_silence_never_repeats_last_turn(self):
        async with asyncio.timeout(4), self.client.ws_connect("/api/turn?persistent=1&continuous=1") as ws:
            for code in [1,4]:
                await ws.send_json({"mode":"voice"})
                await ws.send_bytes(bytes([code])*5120)
                await ws.send_str("stop")
                async for msg in ws:
                    if msg.type == WSMsgType.TEXT and msg.json()["type"] in ("done","error"):
                        break
            self.assertEqual(msg.json()["stage"], "asr")
        self.assertEqual([t for k,t in self.log if k == "llm"], ["你好"])

    async def test_unverified_opener_does_not_reach_tts(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json(dict(mode="text", text="测试并行", first_segment="speak_first",
                                    inspect_prompts=True))
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    self.release.set()
                    continue
                event = msg.json()
                if event["type"] == "prompt_trace":
                    self.assertIn("opener.skipped", [e["phase"] for e in event["events"]])
                    self.assertNotIn("下雨", event["reply"])
                    self.assertTrue(event["reply"].startswith("第一步"))
                    return
            self.fail("missing prompt trace")

    async def test_opening_each_voice_turn_then_switch_back(self):
        self.log.append(("opener_test", True))
        history = []
        async with asyncio.timeout(6), self.client.ws_connect("/api/turn?persistent=1") as ws:
            for strategy in ("speak_first", "speak_first", "think_first"):
                self.release.clear()
                opening = strategy == "speak_first"
                if not opening:
                    self.release.set()
                await ws.send_json(dict(mode="voice", history=history, inspect_prompts=True,
                                        first_segment=strategy))
                await ws.send_bytes(bytes(6400))
                await ws.send_str("stop")
                trace = None
                async for msg in ws:
                    if msg.type == WSMsgType.BINARY:
                        self.release.set()
                        continue
                    event = msg.json()
                    self.assertNotEqual(event["type"], "error")
                    if event["type"] == "prompt_trace":
                        trace = event
                    if event["type"] == "done":
                        break
                self.assertEqual(trace["first_segment"], strategy)
                events = trace["events"]
                phases = [e["phase"] for e in events]
                self.assertEqual(phases.count("talker.opener"), int(opening))
                if opening:
                    self.assertLess(phases.index("pcm.first"), phases.index("thinker.done"))
                    messages = events[phases.index("talker.opener")]["messages"]
                    self.assertEqual(len(messages), 2 + 2*len(history))
                    self.assertEqual(json.loads(messages[-1]["content"])["回答要点"], "")
                    final = events[phases.index("talker.final")]["messages"][-1]
                    self.assertEqual(json.loads(final["content"])["已说"], "我来听听你的想法。")
                    self.assertEqual(trace["reply"], "我来听听你的想法。听到了。")
                history.append(["你好", trace["reply"]])

    async def test_persistent_call(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn?persistent=1") as ws:
            for _ in range(2):
                await ws.send_json({"mode":"voice"})
                await ws.send_bytes(bytes(6400))
                await ws.send_str("stop")
                size = 0
                async for msg in ws:
                    if msg.type == WSMsgType.BINARY:
                        size += len(msg.data)
                    elif msg.json()["type"] == "done":
                        break
                    else:
                        self.assertNotEqual(msg.json()["type"], "error")
                self.assertEqual(size, 9600)
        self.assertEqual(len(self.connections), 1)

    @patch("integrations.alicization.tws_backend.monotonic", side_effect=[10, 10.2, 10.6, 10.7, 11.1])
    async def test_voice(self, clock):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"voice"})
            self.assertEqual((await ws.receive_json())["type"], "asr")
            await ws.send_bytes(bytes(6400))
            self.assertEqual((await ws.receive_json())["text"], "你")
            await ws.send_str("stop")
            packets, events, timings = [], [], []
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    packets.append(len(msg.data))
                else:
                    event = msg.json()
                    if event["type"] == "latency":
                        timings.append((event["role"], event["ms"]))
                    elif event["type"] != "tws":
                        events.append(event["type"])
            self.assertEqual(timings, [("harness", 200), ("harness_done", 600), ("talker_start", 700), ("talker", 400)])
            self.assertEqual(events, ["partial","transcript","llm","reply","tts","done"])
            self.assertEqual(sum(packets), 9600)
            self.assertTrue(all(size % 2 == 0 for size in packets))
            self.assertEqual(self.log, [("asr",6400),("llm","你好"),("talker","简短问候。"),("tts","听到了。")])

    async def test_call_history(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode": "voice", "history": [["我叫小林", "你好"], ["等等", ""]]})
            await ws.send_bytes(bytes(6400))
            await ws.send_str("stop")
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    self.assertNotEqual(msg.json()["type"], "error")
        expected = [{"role": "user", "content": "我叫小林"},
                    {"role": "assistant", "content": "你好"},
                    {"role": "user", "content": "等等"}]
        self.assertIn(("history", "harness", expected), self.log)
        self.assertIn(("history", "talker", expected), self.log)

    async def test_invalid_history(self):
        async with self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode": "voice", "history": [{"role": "system", "content": "bad"}]})
            self.assertEqual((await ws.receive_json())["stage"], "input")
        self.assertEqual(self.log, [])

    async def test_bypass(self):
        for mode in ("text", "preview"):
            async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
                await ws.send_json({"mode":mode, "text":"试听"})
                async for msg in ws:
                    pass
        self.assertEqual(self.log, [("llm","试听"),("talker","简短问候。"),("tts","听到了。"),("tts","试听")])

    async def test_duplicate_tts_key(self):
        os.environ["byte_llm"] = "fake-tts"
        info = await (await self.client.get("/api/config")).json()
        self.assertFalse(info["ready"]["tts"])
        self.assertIn("byte_llm", info["tts_error"])
        self.assertNotIn("fake-tts", str(info))
        async with self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"text", "text":"你好"})
            await ws.receive_json()
            error = await ws.receive_json()
            self.assertEqual((error["type"], error["stage"]), ("error", "tts"))
        self.assertEqual(self.log, [])

    async def test_synthesis_unauthorized(self):
        os.environ["TTS"] = "rejected"
        async with self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"text", "text":"你好"})
            events = [msg.json() async for msg in ws]
        self.assertEqual(events[-1]["stage"], "tts")
        self.assertIn("401", events[-1]["message"])

    async def test_missing_key(self):
        for name in ("VOLC_API_KEY","VOLC_ACCESS_TOKEN","VOLC_APP_ID"):
            os.environ.pop(name, None)
        async with self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"voice"})
            await ws.receive_json()
            error = await ws.receive_json()
            self.assertEqual((error["type"], error["stage"]), ("error", "asr"))
        info = await (await self.client.get("/api/config")).text()
        self.assertNotIn("fake-", info)

    async def test_cloud_credentials(self):
        with patch.dict(os.environ, {"BYTE_PLUS": "fake-asr", "byte_llm": "fake-ark",
                                    "TTS": "fake-tts"}, clear=True):
            self.assertEqual(chat_config(), (ARK_BASE, ARK_MODEL, "fake-ark"))
            self.assertEqual(volc.headers()["X-Api-Key"], "fake-asr")
            self.assertEqual(volc.headers()["X-Api-Resource-Id"], "volc.seedasr.sauc.duration")
            info = await (await self.client.get("/api/config")).json()
            self.assertEqual(info["model"], ARK_MODEL)
            self.assertEqual(info["talker"], "doubao-seed-2-1-lite-260915")
            os.environ["TALKER_MODEL"] = "override"
            self.assertEqual(role_config("TALKER")[1], "override")
            self.assertEqual(role_config("HARNESS")[1], ARK_MODEL)
            self.assertEqual(info["ready"], {"asr": True, "llm": True, "tts": True})
            self.assertNotIn("fake-", str(info))
            del os.environ["byte_llm"]
            self.assertFalse(chat_config()[2])
            self.assertFalse((await (await self.client.get("/api/config")).json())["ready"]["llm"])

    async def test_endpoint_isolation(self):
        os.environ.update(byte_llm="fake-ark", BYTE_PLUS="other-asr", LLM_MODEL="qwen")
        self.assertEqual(volc.headers()["X-Api-Key"], "fake-asr")
        self.assertEqual(chat_config()[1:], ("qwen", "fake-llm"))
        del os.environ["LLM_API_KEY"]
        self.assertFalse(chat_config()[2])
        os.environ["DEEPSEEK_API_KEY"] = "fake-deepseek"
        self.assertFalse(chat_config()[2])
        del os.environ["LLM_BASE_URL"], os.environ["LLM_MODEL"], os.environ["byte_llm"]
        self.assertEqual(chat_config(), ("https://api.deepseek.com", "deepseek-flash", "fake-deepseek"))

    async def test_cancel(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"voice"})
            await ws.send_bytes(bytes(6400))
            await ws.receive_json()
            await ws.receive_json()
        await asyncio.sleep(.05)
        self.assertEqual(self.log, [("asr",6400)])

    async def test_provider_error(self):
        with self.assertRaisesRegex(RuntimeError, "45000001"):
            volc.parse(struct.pack(">BBBBII", 17, 240, 16, 0, 45000001, 0))

    async def test_audio_before_punctuation_and_turn_end(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"text", "text":"测试追加"})
            replies = []
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    self.release.set()
                    continue
                event = msg.json()
                self.assertNotEqual(event["type"], "error")
                if event["type"] == "reply":
                    replies.append(event["text"])
        self.assertTrue(self.release.is_set())
        self.assertEqual(replies, ["这是第一段", "这是第一段接着说。"])
        self.assertEqual([x for x in self.log if x[0]=="tts"], [("tts", replies[-1])])

    async def test_cancel_during_upload(self):
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"text", "text":"测试追加"})
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    break
                self.assertNotEqual(msg.json()["type"], "error")
        async with asyncio.timeout(2):
            while not self.connections[0].is_closing():
                await asyncio.sleep(.01)
        self.release.set()
        self.assertFalse(any(x[0] == "tts" for x in self.log))

    async def test_think_first_audio_before_harness_end(self):
        phases, reply, samples = [], "", 0
        timings = []
        async with asyncio.timeout(5), self.client.ws_connect("/api/turn") as ws:
            await ws.send_json({"mode":"text", "text":"测试并行", "inspect_prompts":True})
            trace = None
            async for msg in ws:
                if msg.type == WSMsgType.BINARY:
                    if not samples:
                        self.assertEqual(phases, ["harness.start", "talker.think"])
                        self.release.set()
                    samples += len(msg.data)//2
                    await ws.send_json({"type":"playback","samples":samples})
                else:
                    event = msg.json()
                    if event["type"] == "prompt_trace":
                        trace = event["events"]
                    if event["type"] == "latency":
                        timings.append(event["role"])
                        self.assertGreaterEqual(event["ms"], 0)
                    if event["type"] == "tws":
                        phases.append(event["phase"])
                    if event["type"] == "reply":
                        reply = event["text"]
                    if event["type"] == "error":
                        self.fail(str(event))
                    if event["type"] == "done":
                        break
        self.assertEqual(phases, ["harness.start","talker.think","harness.done","talker.final"])
        self.assertEqual(timings, ["harness", "talker_start", "talker", "harness_done"])
        steps = [e["phase"] for e in trace]
        self.assertLess(steps.index("pcm.first"), steps.index("thinker.done"))
        self.assertIn("segment.accepted", steps)
        early, final = [json.loads(e["messages"][-1]["content"]) for e in trace if e["phase"].startswith("talker.")]
        self.assertEqual(early["回答要点"], "第一步是验证声音是否正常。")
        self.assertIn("第二步", final["回答要点"])
        self.assertEqual(final["已说"], "第一步，先验证声音。")
        self.assertEqual(reply, "第一步，先验证声音。第二步，检查播放结果。")
        self.assertIn(("prefix", "第一步，先验证声音。"), self.log)
        self.assertGreaterEqual(samples, 9600)
        self.assertEqual([x for x in self.log if x[0]=="tts"], [("tts", reply)])

    async def test_independent_provider_selection(self):
        with patch.dict(os.environ, {"byte_llm": "ark", "DEEPSEEK_API_KEY": "deep",
                                     "TALKER_PROVIDER": "deepseek"}, clear=True):
            self.assertEqual(role_config("HARNESS"), (ARK_BASE, ARK_MODEL, "ark"))
            self.assertEqual(role_config("TALKER"), ("https://api.deepseek.com", "deepseek-flash", "deep"))
            os.environ["TALKER_BASE_URL"] = "https://example.org"
            self.assertIsNone(role_config("TALKER")[2])
            self.assertFalse((await (await self.client.get("/api/config")).json())["ready"]["llm"])
            os.environ["TALKER_API_KEY"] = "custom"
            self.assertEqual(role_config("TALKER")[2], "custom")
