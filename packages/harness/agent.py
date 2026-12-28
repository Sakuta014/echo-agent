from packages.llm.registry import stream_chat


class StreamingHarness:
    def __init__(self, http):
        self.http = http

    def formulate(self, question, history=()):
        return stream_chat(self.http, "HARNESS", [
            {"role":"system", "content":"生成可公开的中文回答要点。首句直接给出准确结论，每个要点用完整短句，以句号结束。避免标题、铺垫、推理过程和自我分析。简单问题一句即可，复杂问题最多六点。"},
            *history,
            {"role":"user", "content":question},
        ], 768)


class ChatReasoner(StreamingHarness):
    """Text-only background handoff for the upstream HarnessRuntime."""

    async def run(self, session_id, instruction):
        return "".join([part async for part in self.formulate(instruction)])
