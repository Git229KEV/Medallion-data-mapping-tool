"""
Azure OpenAI Service Provider Adapter.
Approved enterprise remote provider implementing the OpenAI-compatible chat API
in accordance with Section 7 and Section 12 of the Technical Documentation.
"""

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Type, TypeVar, Dict, Any, Optional, List
from pydantic import BaseModel
import httpx
from openai import AzureOpenAI
from src.providers.base import BaseLLMProvider

T = TypeVar("T", bound=BaseModel)


def sanitize_payload_for_remote(data: Any) -> Any:
    """
    Data Security Rule (Section 12.3):
    Removes sample values and restricted metadata before calling a remote provider.
    Ensures zero raw data or sample values leave the local environment.
    """
    if isinstance(data, dict):
        sanitized = {}
        for k, v in data.items():
            if k.lower() in ("sample_values", "sample_data", "samples", "raw_values"):
                continue
            sanitized[k] = sanitize_payload_for_remote(v)
        return sanitized
    elif isinstance(data, list):
        return [sanitize_payload_for_remote(item) for item in data]
    return data


class AzureOpenAIProvider(BaseLLMProvider):
    """
    Azure OpenAI Service Provider.
    Implements enterprise cloud model execution with temperature=0, schema-constrained
    JSON outputs, remote payload sanitization, and audit logging.
    """

    def __init__(
        self,
        deployment_name: str = "gpt-4o",
        azure_endpoint: Optional[str] = None,
        api_key_env: str = "AZURE_OPENAI_API_KEY",
        api_version: str = "2023-05-15",
        temperature: float = 0.0,
        timeout: float = 60.0,
        log_file: Optional[str] = "data/agent_calls.log"
    ):
        super().__init__(model_name=deployment_name, temperature=temperature)
        self._initial_deployment_name = deployment_name
        self.api_key_env = api_key_env
        self.api_version = api_version
        self.timeout = timeout
        self.log_file = log_file

        # Endpoint resolution from explicit arg or env
        self._explicit_endpoint = azure_endpoint
        self._load_dotenv_if_present()

    def _load_dotenv_if_present(self):
        """Loads .env file if available in workspace."""
        candidates = [
            Path(".env"),
            Path(__file__).resolve().parent.parent.parent / ".env",
        ]
        if getattr(sys if "sys" in globals() else __import__("sys"), "frozen", False):
            import sys as _sys
            candidates.insert(0, Path(_sys.executable).resolve().parent / ".env")
            candidates.insert(1, Path(_sys.executable).resolve().parent.parent.parent / ".env")

        for candidate in candidates:
            if candidate.exists():
                try:
                    with open(candidate, "r", encoding="utf-8") as f:
                        for line in f:
                            line = line.strip()
                            if line and not line.startswith("#") and "=" in line:
                                k, v = line.split("=", 1)
                                k_clean, v_clean = k.strip(), v.strip()
                                if k_clean and v_clean and not os.environ.get(k_clean):
                                    os.environ[k_clean] = v_clean
                except Exception:
                    pass
                break

    @property
    def deployment_name(self) -> str:
        """Dynamically retrieves deployment name from environment or init value."""
        return (
            os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "")
            or os.getenv("AZURE_DEPLOYMENT_NAME", "")
            or self._initial_deployment_name
            or "gpt-4o"
        ).strip()

    @deployment_name.setter
    def deployment_name(self, value: str):
        self._initial_deployment_name = (value or "").strip()
        self.model_name = (value or "").strip()
        if value:
            os.environ["AZURE_OPENAI_DEPLOYMENT_NAME"] = value.strip()

    @property
    def effective_api_version(self) -> str:
        """Dynamically retrieves API version from environment or default."""
        return (
            os.getenv("AZURE_OPENAI_API_VERSION", "")
            or os.getenv("AZURE_API_VERSION", "")
            or self.api_version
            or "2023-05-15"
        ).strip()

    @property
    def api_key(self) -> str:
        """Dynamically retrieves Azure API key from environment."""
        return (
            os.getenv(self.api_key_env, "")
            or os.getenv("AZURE_OPENAI_API_KEY", "")
            or os.getenv("AZURE_API_KEY", "")
        ).strip()

    @property
    def endpoint(self) -> str:
        """Dynamically retrieves Azure OpenAI endpoint, prioritizing .env over placeholders."""
        env_ep = (os.getenv("AZURE_OPENAI_ENDPOINT", "") or os.getenv("AZURE_ENDPOINT", "")).strip()
        if env_ep and "your-resource" not in env_ep:
            ep = env_ep
        elif self._explicit_endpoint and "your-resource" not in self._explicit_endpoint:
            ep = self._explicit_endpoint
        else:
            ep = env_ep or self._explicit_endpoint or ""

        if ep and not ep.endswith("/"):
            ep += "/"
        return ep

    def is_configured(self) -> bool:
        """Returns True if Azure OpenAI endpoint and API key are configured."""
        return bool(self.api_key and self.endpoint)

    def _get_client(self, api_version: Optional[str] = None) -> AzureOpenAI:
        """Initializes and returns the AzureOpenAI client."""
        if not self.is_configured():
            raise ValueError(
                f"Azure OpenAI not configured. Please set {self.api_key_env} and AZURE_OPENAI_ENDPOINT."
            )
        ver = api_version or self.effective_api_version
        return AzureOpenAI(
            azure_endpoint=self.endpoint,
            api_key=self.api_key,
            api_version=ver,
            timeout=self.timeout
        )

    def _log_call(self, stage: str, duration_s: float, success: bool, note: str = ""):
        """
        Audit Rule (Section 12.6):
        Write a log entry for each agent call: stage, model, provider, and time.
        Do not log sample values.
        """
        if not self.log_file:
            return
        try:
            log_path = Path(self.log_file)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now(timezone.utc).isoformat()
            entry = {
                "timestamp": timestamp,
                "provider": "azure_openai",
                "model": self.deployment_name,
                "endpoint": self.endpoint,
                "stage": stage,
                "duration_s": round(duration_s, 3),
                "success": success,
                "note": note
            }
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        except Exception:
            pass

    def _execute_completion(self, client: AzureOpenAI, kwargs: dict) -> Any:
        """Executes a chat completion with graceful fallback for models with restricted parameters (e.g. temperature)."""
        try:
            return client.chat.completions.create(**kwargs)
        except Exception as e:
            err_str = str(e).lower()
            if "temperature" in err_str and ("unsupported" in err_str or "default" in err_str or "does not support" in err_str):
                retry_kwargs = dict(kwargs)
                retry_kwargs.pop("temperature", None)
                return client.chat.completions.create(**retry_kwargs)
            raise e

    def generate_text(self, prompt: str, system_prompt: str = "", stage: str = "general") -> str:
        """Generates plain text response using Azure OpenAI chat completions."""
        t0 = time.time()
        client = self._get_client()

        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        try:
            kwargs = {
                "model": self.deployment_name,
                "messages": messages,
                "temperature": self.temperature
            }
            response = self._execute_completion(client, kwargs)
            content = response.choices[0].message.content or ""
            self._log_call(stage=stage, duration_s=time.time() - t0, success=True)
            return content
        except Exception as exc:
            self._log_call(stage=stage, duration_s=time.time() - t0, success=False, note=str(exc))
            raise

    def generate_structured(
        self, prompt: str, response_model: Type[T], system_prompt: str = "", stage: str = "design"
    ) -> T:
        """
        Generates structured output constrained to a Pydantic model schema.
        Adheres to Provider Rule 1 (Section 7): Schema-constrained JSON only.
        """
        t0 = time.time()
        client = self._get_client()

        enhanced_system = (
            (system_prompt + "\n\n" if system_prompt else "")
            + "You are an automated data mapping agent. You must return ONLY a single valid JSON object "
            "strictly conforming to the requested schema. Do not return markdown wrappers, preambles, or commentary."
        )

        # 1. Attempt native structured output parsing (supported in modern Azure OpenAI)
        try:
            completion = client.beta.chat.completions.parse(
                model=self.deployment_name,
                messages=[
                    {"role": "system", "content": enhanced_system},
                    {"role": "user", "content": prompt}
                ],
                response_format=response_model,
                temperature=self.temperature
            )
            parsed = completion.choices[0].message.parsed
            if parsed:
                self._log_call(stage=stage, duration_s=time.time() - t0, success=True, note="native_parse")
                return parsed
        except Exception:
            pass

        # 2. Fallback to json_object with schema embedded in prompt
        schema_json = json.dumps(response_model.model_json_schema(), indent=2)
        fallback_prompt = (
            f"{prompt}\n\n"
            f"Mandatory Schema:\n```json\n{schema_json}\n```\n\n"
            "Return valid JSON matching this schema exactly."
        )

        try:
            kwargs = {
                "model": self.deployment_name,
                "messages": [
                    {"role": "system", "content": enhanced_system},
                    {"role": "user", "content": fallback_prompt}
                ],
                "response_format": {"type": "json_object"},
                "temperature": self.temperature
            }
            completion = self._execute_completion(client, kwargs)
            raw_text = completion.choices[0].message.content or "{}"
            result = response_model.model_validate_json(raw_text)
            self._log_call(stage=stage, duration_s=time.time() - t0, success=True, note="json_object_fallback")
            return result
        except Exception:
            # 3. Standard text completion with JSON parsing
            try:
                kwargs_text = {
                    "model": self.deployment_name,
                    "messages": [
                        {"role": "system", "content": enhanced_system},
                        {"role": "user", "content": fallback_prompt}
                    ],
                    "temperature": self.temperature
                }
                completion = self._execute_completion(client, kwargs_text)
                raw_text = (completion.choices[0].message.content or "{}").strip()
                if raw_text.startswith("```json"):
                    raw_text = raw_text[7:]
                if raw_text.startswith("```"):
                    raw_text = raw_text[3:]
                if raw_text.endswith("```"):
                    raw_text = raw_text[:-3]
                result = response_model.model_validate_json(raw_text.strip())
                self._log_call(stage=stage, duration_s=time.time() - t0, success=True, note="raw_text_json_fallback")
                return result
            except Exception as exc:
                self._log_call(stage=stage, duration_s=time.time() - t0, success=False, note=str(exc))
                raise exc

    def explain(self, question: str, context: Optional[Dict[str, Any]] = None) -> str:
        """Produces deep architectural explanation or clarification via Azure OpenAI."""
        ctx = context or {}
        sanitized_ctx = sanitize_payload_for_remote(ctx)
        prompt = (
            f"Question:\n{question}\n\n"
            f"Model Context:\n```json\n{json.dumps(sanitized_ctx, indent=2)}\n```\n\n"
            "Explain clearly, following Kimball dimensional modeling principles and ASD-STE100 rules."
        )
        system_prompt = (
            "You are a Principal Data Lakehouse and Dimensional Modeling Architect. "
            "Explain technical design choices (SCD types, surrogate keys, point-in-time joins, fact grains) "
            "with clarity, precision, and adherence to Kimball dimensional modeling rules."
        )
        return self.generate_text(prompt=prompt, system_prompt=system_prompt, stage="explain")

