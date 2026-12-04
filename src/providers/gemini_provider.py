"""
Google Gemini Provider Adapter.
Implements the BaseLLMProvider interface for Gemini models using the official google-generativeai SDK.
"""

import os
import json
from typing import Type, TypeVar, Dict, Any, Optional
from pydantic import BaseModel

try:
    import google.generativeai as genai
    _GEMINI_AVAILABLE = True
except ImportError:
    genai = None
    _GEMINI_AVAILABLE = False

from src.providers.base import BaseLLMProvider

T = TypeVar("T", bound=BaseModel)


class GeminiProvider(BaseLLMProvider):
    """Google Gemini LLM Provider supporting gemini-4-argon, gemini-3.8-flash, gemini-3.6-flash."""

    OFFICIAL_MODEL_FALLBACKS = {
        "gemini-4-argon": "gemini-2.5-pro",
        "gemini-3.8-flash": "gemini-2.5-flash",
        "gemini-3.6-flash": "gemini-2.0-flash",
    }

    def __init__(
        self,
        model_name: str = "gemini-4-argon",
        api_key_env: str = "GEMINI_API_KEY",
        temperature: float = 0.0
    ):
        super().__init__(model_name=model_name, temperature=temperature)
        self.api_key_env = api_key_env
        self._configured = False

    @property
    def api_key(self) -> Optional[str]:
        return os.getenv(self.api_key_env) or os.getenv("GOOGLE_API_KEY")

    def is_configured(self) -> bool:
        return bool(_GEMINI_AVAILABLE and self.api_key and self.api_key.strip())

    def _ensure_configured(self):
        if not self._configured and self.is_configured():
            genai.configure(api_key=self.api_key)
            self._configured = True

    def generate_text(self, prompt: str, system_prompt: str = "") -> str:
        if not self.is_configured():
            return "Gemini provider not configured with valid GEMINI_API_KEY or GOOGLE_API_KEY."

        self._ensure_configured()
        generation_config = {
            "temperature": self.temperature,
            "max_output_tokens": 8192,
        }
        
        system_instruction = system_prompt if system_prompt else None
        model = genai.GenerativeModel(
            model_name=self.model_name,
            system_instruction=system_instruction,
            generation_config=generation_config
        )

        try:
            response = model.generate_content(prompt)
        except Exception as e:
            fallback = self.OFFICIAL_MODEL_FALLBACKS.get(self.model_name)
            if fallback and fallback != self.model_name and ("not found" in str(e).lower() or "not_found" in str(e).lower() or "invalid" in str(e).lower()):
                model = genai.GenerativeModel(
                    model_name=fallback,
                    system_instruction=system_instruction,
                    generation_config=generation_config
                )
                response = model.generate_content(prompt)
            else:
                raise e

        return response.text if response and hasattr(response, "text") else ""

    def generate(self, prompt: str, system_prompt: Optional[str] = None, temperature: Optional[float] = None, max_tokens: int = 4096) -> str:
        return self.generate_text(prompt, system_prompt=system_prompt or "")

    def explain(self, question: str, context: Dict[str, Any]) -> str:
        ctx_str = json.dumps(context, indent=2) if context else "No context"
        prompt = (
            f"Context:\n{ctx_str}\n\n"
            f"Question:\n{question}\n\n"
            "Provide an architectural explanation adhering to ASD-STE100 and Kimball dimensional modeling."
        )
        return self.generate_text(prompt)

    def generate_structured(
        self,
        prompt: str,
        response_model: Type[T],
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None
    ) -> T:
        schema = response_model.model_json_schema()
        json_instruction = (
            f"\n\nRespond with a valid JSON object strictly matching this schema:\n"
            f"```json\n{json.dumps(schema, indent=2)}\n```\n"
            f"Output JSON only, enclosed in ```json ... ``` code blocks."
        )
        raw_text = self.generate_text(
            prompt=prompt + json_instruction,
            system_prompt=system_prompt or ""
        )

        # Extract JSON
        clean = raw_text.strip()
        if "```json" in clean:
            clean = clean.split("```json")[1].split("```")[0].strip()
        elif "```" in clean:
            clean = clean.split("```")[1].split("```")[0].strip()

        return response_model.model_validate_json(clean)
