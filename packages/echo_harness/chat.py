"""Stateless single-request Reasoner. Reusable by the voice server and handoff adapter."""
import os


ARK_BASE = "https://ark.cn-beijing.volces.com/api/v3"
ARK_MODEL = "doubao-seed-2-2-turbo-261215"
DEEPSEEK_BASE = "https://api.deepseek.com"


def chat_config():
    explicit = os.getenv("LLM_API_KEY")
    ark = os.getenv("byte_llm")
    deepseek = os.getenv("DEEPSEEK_API_KEY")
    default = DEEPSEEK_BASE if deepseek and not (explicit or ark) else ARK_BASE
    base = (os.getenv("LLM_BASE_URL") or default).rstrip("/")
    # Provider-specific credentials must never follow a custom endpoint.
    key = explicit
    if base == ARK_BASE:
        key = key or ark
    elif base == DEEPSEEK_BASE:
        key = key or deepseek
    model = os.getenv("LLM_MODEL") or ("deepseek-flash" if base == DEEPSEEK_BASE else ARK_MODEL)
    return base, model, key


class ChatReasoner:
    def __init__(self, http):
        self.http = http

    async def run(self, session_id: str, instruction: str) -> str:
        base, model, key = chat_config()
        if not key:
            raise ValueError("缺少 LLM_API_KEY（方舟也可用 byte_llm），可切换到语音试听")
        body = {"model": model,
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
