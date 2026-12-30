import json

from packages.llm.registry import stream_chat


class Talker:
    def __init__(self, http, trace=None):
        self.trace = trace
        self.http = http

    def speak(self, question, notes, spoken, final, history=()):
        instruction = (
            "只补充还没说的回答，简洁收尾。若尚未开口，直接完整回答。"
            if final else "基于已有完整要点，只说一句新的、确定的短句，二十字以内。不要预告或总结。"
        )
        return stream_chat(self.http, "TALKER", [
            {"role":"system", "content":"你是 Echo 的口语表达模型。只输出可直接朗读的中文，不提内部流程，不复述已说内容，不编造信息。"+instruction},
            *history,
            {"role":"user", "content":json.dumps({"问题":question, "回答要点":notes, "已说":spoken}, ensure_ascii=False)},
        ], 384 if final else 64, trace=self.trace, stage="talker.final" if final else "talker.think")
