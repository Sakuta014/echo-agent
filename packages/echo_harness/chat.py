"""Stateless single-request Reasoner. Reusable by the voice server and handoff adapter."""
import os


class ChatReasoner:
    def __init__(self, http):
        self.http = http

    async def run(self, session_id: str, instruction: str) -> str:
        key = os.getenv("LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY")
        if not key:
            raise ValueError("缺少 LLM_API_KEY，可切换到语音试听")
        base = os.getenv("LLM_BASE_URL", "https://api.deepseek.com").rstrip("/")
        body = {"model": os.getenv("LLM_MODEL", "deepseek-flash"),
                "messages": [{"role": "system", "content": "你是 Echo 语音助手。用简短自然的中文口语回答，避免 Markdown，尽量在一百字以内。"},
                             {"role": "user", "content": instruction}],
                "stream": False}
        async with self.http.post(base + "/chat/completions", json=body,
                                  headers={"Authorization": f"Bearer {key}"}, allow_redirects=False) as response:
            response.raise_for_status()
            reply = (await response.json())["choices"][0]["message"]["content"]
            if not reply or not reply.strip():
                raise RuntimeError("模型没有返回文本")
            return reply.strip()
