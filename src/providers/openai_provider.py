"""
OpenAI ChatGPT Provider Adapter.
Implements the BaseLLMProvider interface for direct OpenAI models (gpt-4o, gpt-4o-mini, o1, o3-mini).
"""

import os
import json
from typing import Type, TypeVar, Dict, Any, Optional
from pydantic import BaseModel
from openai import OpenAI
from src.providers.base import BaseLLMProvider

T = TypeVar("T", bound=BaseModel)


class OpenAIProvider(BaseLLMProvider):
    """Direct OpenAI API Provider supporting GPT-4o, GPT-4o-mini, o1, o3-mini, etc."""

    def __init__(
        self,
        model_name: str = "gpt-4o",
        api_key_env: str = "OPENAI_API_KEY",
        temperature: float = 0.0,
        base_url: Optional[str] = None
    ):
        super().__init__(model_name=model_name, temperature=temperature)
        self.api_key_env = api_key_env
        self.base_url = base_url or os.getenv("OPENAI_BASE_URL")
        self._client: Optional[OpenAI] = None

    @property
    def api_key(self) -> Optional[str]:
        return os.getenv(self.api_key_env)

    def is_configured(self) -> bool:
        return bool(self.api_key and self.api_key.strip())

    def _get_client(self) -> OpenAI:
        if not self._client:
            key = (self.api_key or "").strip() or "sk-placeholder-unconfigured"
            kwargs = {"api_key": key}
            if self.base_url:
                kwargs["base_url"] = self.base_url
            self._client = OpenAI(**kwargs)
        return self._client

    def generate_text(self, prompt: str, system_prompt: str = "") -> str:
        if not self.is_configured():
            return "OpenAI provider not configured with valid OPENAI_API_KEY."

        client = self._get_client()
        messages = []
        if system_prompt and not self.model_name.startswith("o1"):
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        kwargs: Dict[str, Any] = {
            "model": self.model_name,
            "messages": messages,
        }
        if not self.model_name.startswith("o1") and not self.model_name.startswith("o3"):
            kwargs["temperature"] = self.temperature

        completion = client.chat.completions.create(**kwargs)
        return completion.choices[0].message.content or ""

    def generate(self, prompt: str, system_prompt: Optional[str] = None, temperature: Optional[float] = None, max_tokens: int = 4096) -> str:
        return self.generate_text(prompt, system_prompt=system_prompt or "")

    def explain(self, question: str, context: Dict[str, Any]) -> str:
        ctx_str = json.dumps(context, indent=2) if context else "No context"
        prompt = (
            f"Context:\n{ctx_str}\n\n"
            f"Question:\n{question}\n\n"
            "Provide an architectural explanation adhering to ASD-STE100 and Kimball dimensional modeling."
        )
        return self.generate_text(prompt, system_prompt="You are a principal data warehouse architect.")

    def generate_structured(
        self,
        prompt: str,
        response_model: Type[T],
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None
    ) -> T:
        client = self._get_client()
        try:
            # Native structured parsing
            messages = []
            if system_prompt and not self.model_name.startswith("o1"):
                messages.append({"role": "system", "content": system_prompt})
            messages.append({"role": "user", "content": prompt})
            
            completion = client.beta.chat.completions.parse(
                model=self.model_name,
                messages=messages,
                response_format=response_model
            )
            return completion.choices[0].message.parsed
        except Exception:
            schema = response_model.model_json_schema()
            fallback_prompt = f"{prompt}\n\nRequired JSON Schema:\n```json\n{json.dumps(schema, indent=2)}\n```\nReturn JSON only."
            raw_text = self.generate_text(fallback_prompt, system_prompt=system_prompt or "")
            clean = raw_text.strip()
            if "```json" in clean:
                clean = clean.split("```json")[1].split("```")[0].strip()
            elif "```" in clean:
                clean = clean.split("```")[1].split("```")[0].strip()
            return response_model.model_validate_json(clean)
