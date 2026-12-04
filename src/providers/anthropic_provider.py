"""
Anthropic Claude Provider Adapter.
Implements the BaseLLMProvider interface for Claude models using the official anthropic SDK.
Adheres strictly to Section 7 and Section 12 of Data Mapping Tool Technical Documentation:
- Schema-constrained output matching the Canonical Mapping schema via Claude Tool Use
- Temperature 0 for all design stages (Silver, Gold, Repair, Mapping)
- ASD-STE100 technical documentation rules for explanations
- Privacy: Never transmit sample values/profiling rows to remote endpoints
- Hard Rules: Never invent source tables/columns, link every target to a source/rule,
  mark inferred relations with confidence & reason, open questions for missing info,
  maintain Bronze -> Silver -> Gold lineage.
"""

import os
import json
from typing import Type, TypeVar, Dict, Any, Optional
from pydantic import BaseModel

try:
    import anthropic
    _ANTHROPIC_AVAILABLE = True
except ImportError:
    anthropic = None
    _ANTHROPIC_AVAILABLE = False

from src.providers.base import BaseLLMProvider

T = TypeVar("T", bound=BaseModel)


class AnthropicProvider(BaseLLMProvider):
    """
    Anthropic Claude LLM Provider supporting:
    - claude-fable-5-1 (Claude Fable 5.1)
    - claude-opus-5-5 (Claude Opus 5.5)
    - claude-sonnet-5-5 (Claude Sonnet 5.5)
    - claude-haiku-5-5 (Claude Haiku 5.5)
    Supports ANTHROPIC_API_KEY, CLAUDE_API_KEY, or LLM_API_KEY.
    """

    OFFICIAL_MODEL_FALLBACKS = {
        "claude-fable-5-1": "claude-3-7-sonnet-20250219",
        "claude-opus-5-5": "claude-3-opus-20240229",
        "claude-sonnet-5-5": "claude-3-5-sonnet-20241022",
        "claude-haiku-5-5": "claude-3-5-haiku-20241022",
    }

    def __init__(
        self,
        model_name: str = "claude-sonnet-5-5",
        api_key_env: str = "ANTHROPIC_API_KEY",
        temperature: float = 0.0
    ):
        super().__init__(model_name=model_name, temperature=temperature)
        self.api_key_env = api_key_env
        self._client: Optional[Any] = None

    @property
    def api_key(self) -> Optional[str]:
        return (
            os.getenv(self.api_key_env)
            or os.getenv("ANTHROPIC_API_KEY")
            or os.getenv("CLAUDE_API_KEY")
            or os.getenv("LLM_API_KEY")
        )

    def is_configured(self) -> bool:
        return bool(_ANTHROPIC_AVAILABLE and self.api_key and self.api_key.strip())

    def _get_client(self):
        if not self._client:
            if not _ANTHROPIC_AVAILABLE:
                raise ImportError("The 'anthropic' package is not installed. Run: pip install anthropic")
            self._client = anthropic.Anthropic(api_key=self.api_key)
        return self._client

    def generate_text(self, prompt: str, system_prompt: str = "") -> str:
        if not self.is_configured():
            return "Anthropic Claude provider not configured with valid ANTHROPIC_API_KEY or CLAUDE_API_KEY."

        client = self._get_client()
        messages = [{"role": "user", "content": prompt}]
        params: Dict[str, Any] = {
            "model": self.model_name,
            "messages": messages,
            "max_tokens": 4096,
            "temperature": self.temperature  # 0.0 per Rule 2 of Technical Documentation
        }
        if system_prompt:
            params["system"] = system_prompt

        try:
            resp = client.messages.create(**params)
        except Exception as e:
            fallback = self.OFFICIAL_MODEL_FALLBACKS.get(self.model_name)
            if fallback and fallback != self.model_name and ("not_found" in str(e).lower() or "not found" in str(e).lower()):
                params["model"] = fallback
                resp = client.messages.create(**params)
            else:
                raise e

        text_blocks = [b.text for b in resp.content if hasattr(b, "text")]
        return "\n".join(text_blocks) if text_blocks else ""

    def generate(self, prompt: str, system_prompt: Optional[str] = None, temperature: Optional[float] = None, max_tokens: int = 4096) -> str:
        return self.generate_text(prompt, system_prompt=system_prompt or "")

    def explain(self, question: str, context: Dict[str, Any]) -> str:
        """
        Explains architectural rationales using Claude, adhering strictly to
        ASD-STE100 and Kimball dimensional modeling principles.
        """
        ctx_str = json.dumps(context, indent=2) if context else "No context"
        system_prompt = (
            "You are a Principal Data Warehouse Architect specializing in Medallion Lakehouses "
            "and Kimball dimensional modeling. Adhere strictly to ASD-STE100 Simplified Technical English: "
            "keep sentences short (under 20 words per procedural instruction), use active voice only, "
            "use standard technical verbs (Extract, Conform, Transform, Load, Validate), "
            "and explain dimensional grains, SCD Type 1 vs SCD Type 2, and point-in-time joins with clear architectural rationale."
        )
        prompt = (
            f"Context:\n```json\n{ctx_str}\n```\n\n"
            f"Question:\n{question}\n\n"
            "Provide a concise, authoritative explanation following ASD-STE100."
        )
        return self.generate_text(prompt, system_prompt=system_prompt)

    def generate_structured(
        self,
        prompt: str,
        response_model: Type[T],
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None
    ) -> T:
        """
        Returns structured output strictly adhering to response_model schema.
        Uses Claude Tool Use for schema constraint (Rule 1 of Section 7).
        """
        if not self.is_configured():
            raise RuntimeError("Anthropic Claude provider not configured. Add ANTHROPIC_API_KEY to .env.")

        client = self._get_client()
        schema = response_model.model_json_schema()
        tool_name = response_model.__name__

        doc_rules = (
            "You are an expert Medallion Lakehouse and Kimball dimensional modeler. "
            "Follow these mandatory rules from Section 7 of the Technical Documentation:\n"
            "1. Never invent a source table or source column.\n"
            "2. Link every target column to a real source column or to an explicit rule.\n"
            "3. Mark a relationship or key as 'inferred' if the metadata does not prove it, and include confidence (0.0-1.0) and a one-line reason.\n"
            "4. Add missing information to open_questions instead of assuming.\n"
            "5. Maintain lineage from Bronze to Silver to Gold for every column.\n"
            "6. All transformation descriptions must adhere to ASD-STE100 (Simplified Technical English)."
        )
        full_system = f"{doc_rules}\n\n{system_prompt}" if system_prompt else doc_rules

        # 1. First attempt: Claude Tool Use for schema-constrained output
        try:
            tools = [{
                "name": tool_name,
                "description": f"Output structured mapping data strictly matching {tool_name} schema.",
                "input_schema": schema
            }]
            response = client.messages.create(
                model=self.model_name,
                messages=[{"role": "user", "content": prompt}],
                system=full_system,
                tools=tools,
                tool_choice={"type": "tool", "name": tool_name},
                max_tokens=8192,
                temperature=self.temperature  # 0.0 per Rule 2
            )
            for block in response.content:
                if block.type == "tool_use" and block.name == tool_name:
                    return response_model.model_validate(block.input)
        except Exception:
            pass

        # 2. Fallback: Prompt JSON instruction with Markdown block extraction
        json_instruction = (
            f"\n\nRespond with a valid JSON object strictly matching this schema:\n"
            f"```json\n{json.dumps(schema, indent=2)}\n```\n"
            f"Output JSON only, enclosed in ```json ... ``` code blocks."
        )
        raw_text = self.generate_text(
            prompt=prompt + json_instruction,
            system_prompt=full_system
        )
        clean = raw_text.strip()
        if "```json" in clean:
            clean = clean.split("```json")[1].split("```")[0].strip()
        elif "```" in clean:
            clean = clean.split("```")[1].split("```")[0].strip()

        data = json.loads(clean)
        return response_model.model_validate(data)
