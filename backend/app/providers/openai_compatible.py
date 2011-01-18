"""OpenAI 兼容供应商 — 用于 Codex / DeepSeek / 本地模型等"""
import json
from typing import AsyncGenerator, List, Optional

import httpx

from ..config import settings
from .base import BaseProvider, ProviderError


class OpenAICompatibleProvider(BaseProvider):
    name = "openai"
    default_model = settings.openai_model
    models = [
        "gpt-4o",
        "gpt-4o-mini",
        "gpt-4-turbo",
        "gpt-3.5-turbo",
        "o3-mini",
    ]

    @property
    def configured(self) -> bool:
        return bool(settings.openai_api_key)

    def _headers(self) -> dict:
        if not settings.openai_api_key:
            raise ProviderError("OPENAI_API_KEY 未配置")
        return {
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json",
        }

    async def chat_stream(
        self,
        messages: List[dict],
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> AsyncGenerator[str, None]:
        payload = {
            "model": model or settings.openai_model,
            "messages": messages,
            "stream": True,
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        url = f"{settings.openai_base_url.rstrip('/')}/chat/completions"
        try:
            async with httpx.AsyncClient(timeout=settings.request_timeout) as client:
                async with client.stream("POST", url, headers=self._headers(), json=payload) as resp:
                    if resp.status_code != 200:
                        text = await resp.aread()
                        raise ProviderError(f"OpenAI 返回 {resp.status_code}: {text.decode(errors='ignore')[:500]}")
                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        if line.startswith("data: "):
                            data = line[6:]
                        else:
                            data = line
                        if data == "[DONE]":
                            break
                        try:
                            obj = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        choices = obj.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta", {})
                        content = delta.get("content")
                        if content:
                            yield content
        except httpx.HTTPError as e:
            raise ProviderError(f"OpenAI 请求失败: {e}") from e
