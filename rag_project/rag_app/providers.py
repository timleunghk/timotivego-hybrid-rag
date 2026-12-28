from typing import Generator
from django.conf import settings
from openai import OpenAI


class HybridAIProvider:
    """Unified wrapper for OpenRouter (Cloud DeepSeek) and Local Ollama."""

    def __init__(self):
        self.cfg = settings.RAG_CONFIG

    def _get_client(self, mode: str) -> OpenAI:
        if mode == "local":
            return OpenAI(
                base_url=self.cfg["LOCAL_BASE_URL"],
                api_key=self.cfg["LOCAL_API_KEY"],
            )
        return OpenAI(
            base_url=self.cfg["CLOUD_BASE_URL"],
            api_key=self.cfg["CLOUD_API_KEY"],
            default_headers={
                "HTTP-Referer": "https://timotivego.com",
                "X-Title": "HKGAI RAG MVP",
            },
        )

    def embed_text(self, text: str) -> list[float]:
        mode = self.cfg["EMBEDDING_MODE"]
        client = self._get_client(mode)
        model = (
            self.cfg["LOCAL_EMBED_MODEL"]
            if mode == "local"
            else self.cfg["CLOUD_EMBED_MODEL"]
        )
        resp = client.embeddings.create(model=model, input=text)
        return resp.data[0].embedding

    def stream_chat(
        self,
        messages: list[dict],
        force_local: bool = False,
    ) -> tuple[str, Generator[str, None, None]]:
        mode = "local" if (force_local or self.cfg["LLM_MODE"] == "local") else "cloud"
        client = self._get_client(mode)
        model = (
            self.cfg["LOCAL_CHAT_MODEL"]
            if mode == "local"
            else self.cfg["CLOUD_CHAT_MODEL"]
        )

        def _generator():
            stream = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=0.2,
                stream=True,
            )
            for chunk in stream:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if delta:
                    yield delta

        return mode, _generator()