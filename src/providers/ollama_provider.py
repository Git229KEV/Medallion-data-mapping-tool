"""
Local Ollama Provider Adapter.
Implements the provider interface via Ollama's OpenAI-compatible endpoint.
"""

import json
import os
from typing import Type, TypeVar, Dict, Any, Optional
from pydantic import BaseModel
from openai import OpenAI
from src.providers.base import BaseLLMProvider

T = TypeVar("T", bound=BaseModel)


class OllamaProvider(BaseLLMProvider):
    """Local provider connecting to Ollama (http://localhost:11434/v1)."""

    def __init__(
        self,
        model_name: str = "llama3.1:8b",
        base_url: str = "http://localhost:11434/v1",
        api_key_env: str = "OLLAMA_API_KEY",
        temperature: float = 0.0,
        timeout: float = 60.0
    ):
        super().__init__(model_name=model_name, temperature=temperature)
        self.base_url = base_url
        raw_key = os.getenv(api_key_env, "")
        api_key = raw_key.strip() if (raw_key and raw_key.strip()) else "ollama"
        self.client = OpenAI(base_url=self.base_url, api_key=api_key, timeout=timeout)

    def is_available(self) -> bool:
        """Checks if local Ollama daemon is running and reachable."""
        try:
            import urllib.request
            probe_url = self.base_url.replace("/v1", "")
            req = urllib.request.Request(probe_url, headers={"User-Agent": "AntigravityProbe"}, method="GET")
            with urllib.request.urlopen(req, timeout=1.2):
                return True
        except Exception:
            return False


    def generate_text(self, prompt: str, system_prompt: str = "") -> str:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        response = self.client.chat.completions.create(
            model=self.model_name,
            messages=messages,
            temperature=self.temperature
        )
        return response.choices[0].message.content or ""

    def generate_structured(self, prompt: str, response_model: Type[T], system_prompt: str = "") -> T:
        """Requests schema-constrained JSON output and parses it into the Pydantic model."""
        enhanced_system = (
            (system_prompt + "\n\n" if system_prompt else "")
            + "You must return valid JSON strictly conforming to the requested schema. Do not return markdown wraps or extra commentary."
        )

        try:
            # First try native structured outputs if supported by provider
            completion = self.client.beta.chat.completions.parse(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": enhanced_system},
                    {"role": "user", "content": prompt}
                ],
                response_format=response_model,
                temperature=self.temperature
            )
            return completion.choices[0].message.parsed
        except Exception:
            # Fallback to json_object with schema injected in prompt
            schema_json = json.dumps(response_model.model_json_schema(), indent=2)
            fallback_prompt = f"{prompt}\n\nRequired JSON Schema:\n```json\n{schema_json}\n```"
            completion = self.client.chat.completions.create(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": enhanced_system},
                    {"role": "user", "content": fallback_prompt}
                ],
                response_format={"type": "json_object"},
                temperature=self.temperature
            )
            raw_text = completion.choices[0].message.content or "{}"
            return response_model.model_validate_json(raw_text)

    def explain(self, question: str, context: Dict[str, Any]) -> str:
        prompt = (
            f"Question:\n{question}\n\n"
            f"Context:\n```json\n{json.dumps(context, indent=2)}\n```\n\n"
            "Provide a concise, technical explanation."
        )
        return self.generate_text(prompt, system_prompt="You are a principal data warehouse architect.")
