import logging
from typing import Any, Dict, Optional

import httpx

logger = logging.getLogger("pata.llm")


class LLMUsage:
    def __init__(self):
        self.calls = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.errors = 0

    def snapshot(self) -> Dict[str, int]:
        return {
            "calls": self.calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "errors": self.errors,
        }


class LLMAdapter:
    """OpenAI-compatible chat adapter. Entirely optional: the deterministic
    pipeline must work with no key configured."""

    def __init__(self, base_url: Optional[str], api_key: Optional[str], model: str, timeout_s: float):
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or ""
        self.model = model
        self.timeout_s = timeout_s
        self.usage = LLMUsage()

    @property
    def available(self) -> bool:
        return bool(self.base_url and self.api_key and self.model)

    async def chat_json(self, system: str, user: str, max_output_tokens: int = 500) -> Optional[Dict[str, Any]]:
        if not self.available:
            return None
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_tokens": max_output_tokens,
            "response_format": {"type": "json_object"},
        }
        try:
            import time

            started = time.perf_counter()
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            logger.info("llm call model=%s status=%s ms=%s", self.model, resp.status_code, elapsed_ms)
            resp.raise_for_status()
        except Exception as exc:
            self.usage.errors += 1
            logger.warning("llm call failed reason=%s", type(exc).__name__)
            return None
        data = resp.json()
        usage = data.get("usage") or {}
        self.usage.calls += 1
        self.usage.prompt_tokens += int(usage.get("prompt_tokens") or 0)
        self.usage.completion_tokens += int(usage.get("completion_tokens") or 0)
        try:
            content = data["choices"][0]["message"]["content"]
            import json

            return json.loads(content)
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            self.usage.errors += 1
            logger.warning("llm response unparsable reason=%s", type(exc).__name__)
            return None
