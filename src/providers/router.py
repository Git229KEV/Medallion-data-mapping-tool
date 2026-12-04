"""
Provider Router - Multi-Model AI Orchestrator.
Supports Auto-Tiered Routing:
- Ollama for basic tasks (classification, preliminary metadata checks, simple summarization).
- Azure OpenAI (Approved Enterprise Remote Provider) for high-end tasks (Silver conforming, Kimball Gold Star schema, V01-V15 validation repair, ASD-STE100 explanations, Mermaid ERDs).
Also supports user-selected dedicated providers: Google Gemini, Anthropic Claude, OpenAI ChatGPT, and local/cloud Ollama.
"""

import os
from pathlib import Path
from typing import Type, TypeVar, Dict, Any, Optional, List
from pydantic import BaseModel
import yaml

from src.providers.base import BaseLLMProvider
from src.providers.ollama_provider import OllamaProvider
from src.providers.azure_provider import AzureOpenAIProvider
from src.providers.anthropic_provider import AnthropicProvider
from src.providers.gemini_provider import GeminiProvider
from src.providers.openai_provider import OpenAIProvider

T = TypeVar("T", bound=BaseModel)

# Known latest models catalog
SUPPORTED_MODELS = {
    "azure": [
        {"id": "gpt-6.1-terra", "name": "Azure GPT-6.1 Terra (Deployed)", "tier": "high-end"},
        {"id": "gpt-4o", "name": "Azure GPT-4o Omni", "tier": "high-end"},
        {"id": "gpt-4o-mini", "name": "Azure GPT-4o Mini", "tier": "basic"},
        {"id": "o1", "name": "Azure OpenAI o1 (Reasoning)", "tier": "high-end"},
        {"id": "o3-mini", "name": "Azure OpenAI o3-mini", "tier": "high-end"},
    ],
    "gemini": [
        {"id": "gemini-4-argon", "name": "Gemini 4 Argon (Frontier Reasoning)", "tier": "high-end"},
        {"id": "gemini-3.8-flash", "name": "Gemini 3.8 Flash (High-Throughput Hybrid)", "tier": "high-end"},
        {"id": "gemini-3.6-flash", "name": "Gemini 3.6 Flash (Fast & Efficient)", "tier": "basic"},
    ],
    "claude": [
        {"id": "claude-fable-5-1", "name": "Claude Fable 5.1", "tier": "high-end"},
        {"id": "claude-opus-5-5", "name": "Claude Opus 5.5", "tier": "high-end"},
        {"id": "claude-sonnet-5-5", "name": "Claude Sonnet 5.5", "tier": "high-end"},
        {"id": "claude-haiku-5-5", "name": "Claude Haiku 5.5", "tier": "basic"},
    ],
    "chatgpt": [
        {"id": "gpt-4o", "name": "OpenAI GPT-4o (Omni)", "tier": "high-end"},
        {"id": "gpt-4o-mini", "name": "OpenAI GPT-4o Mini", "tier": "basic"},
        {"id": "o1", "name": "OpenAI o1 Reasoning Model", "tier": "high-end"},
        {"id": "o3-mini", "name": "OpenAI o3-mini (High Speed Reasoning)", "tier": "high-end"},
    ],
    "ollama": [
        {"id": "llama3.1:8b", "name": "Ollama Llama 3.1 8B (Default Basic)", "tier": "basic"},
        {"id": "llama3.2:3b", "name": "Ollama Llama 3.2 3B (Lightweight)", "tier": "basic"},
        {"id": "mistral:latest", "name": "Ollama Mistral 7B", "tier": "basic"},
        {"id": "qwen2.5-coder:7b", "name": "Ollama Qwen 2.5 Coder 7B", "tier": "basic"},
    ]
}


class ProviderRouter(BaseLLMProvider):
    """
    Router coordinating Ollama (basic tasks) and Azure OpenAI (high-end/main tasks),
    or user-selected model providers (Gemini, Claude, ChatGPT, Ollama, Azure).
    """

    def __init__(self, config_path: str = "config.yaml"):
        self.config = self._load_config(config_path)
        self.mode = os.getenv("AI_ROUTING_MODE", "tiered")  # "tiered", "azure", "gemini", "claude", "chatgpt", "ollama"
        self.active_model_override = os.getenv("ACTIVE_AI_MODEL", "")

        # 1. Local / Cloud Ollama Provider (for basic tasks: classify, ingest checks, summarization)
        local_cfg = self.config.get("provider", {}).get("local", {})
        ollama_model = os.getenv("OLLAMA_MODEL") or local_cfg.get("default_model", "llama3.1:8b")
        ollama_url = os.getenv("OLLAMA_BASE_URL") or local_cfg.get("base_url", "http://localhost:11434/v1")
        self.local_provider = OllamaProvider(
            model_name=ollama_model,
            base_url=ollama_url,
            api_key_env="OLLAMA_API_KEY",
            temperature=0.0
        )

        # 2. Approved Enterprise Azure OpenAI Provider (for high-end/main tasks: silver, gold, repair, explain)
        azure_cfg = self.config.get("provider", {}).get("azure", {})
        if not azure_cfg:
            remote_cfg = self.config.get("provider", {}).get("remote", {})
            if remote_cfg.get("type") in ("azure", "azure_openai", "openai_compat"):
                azure_cfg = remote_cfg

        azure_deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME") or azure_cfg.get("deployment_name", "gpt-6.1-terra")
        azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT") or azure_cfg.get("azure_endpoint", "https://csvtoeib.openai.azure.com/")
        azure_ver = os.getenv("AZURE_OPENAI_API_VERSION") or azure_cfg.get("api_version", "2023-05-15")

        self.azure_provider = AzureOpenAIProvider(
            deployment_name=azure_deployment,
            azure_endpoint=azure_endpoint,
            api_key_env="AZURE_OPENAI_API_KEY",
            api_version=azure_ver,
            temperature=0.0
        )

        # 3. Google Gemini Provider
        gemini_model = os.getenv("GEMINI_MODEL", "gemini-4-argon")
        self.gemini_provider = GeminiProvider(
            model_name=gemini_model,
            api_key_env="GEMINI_API_KEY",
            temperature=0.0
        )

        # 4. Anthropic Claude Provider
        claude_model = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
        self.anthropic_provider = AnthropicProvider(
            model_name=claude_model,
            api_key_env="ANTHROPIC_API_KEY",
            temperature=0.0
        )

        # 5. Direct OpenAI ChatGPT Provider
        chatgpt_model = os.getenv("OPENAI_MODEL", "gpt-4o")
        self.openai_provider = OpenAIProvider(
            model_name=chatgpt_model,
            api_key_env="OPENAI_API_KEY",
            temperature=0.0
        )

        # Apply active_model_override to the relevant provider
        if self.active_model_override:
            m = self.active_model_override
            if m.startswith("claude"):
                self.anthropic_provider.model_name = m
            elif m.startswith("gemini"):
                self.gemini_provider.model_name = m
            elif m.startswith("gpt") or m.startswith("o1") or m.startswith("o3"):
                self.azure_provider.deployment_name = m
                self.openai_provider.model_name = m
            elif m.startswith("llama") or m.startswith("mistral") or m.startswith("qwen"):
                self.local_provider.model_name = m

        router_cfg = self.config.get("router", {})
        self.route_explanations_to_remote = router_cfg.get("route_explanations_to_remote", True)
        self.route_repairs_to_remote = router_cfg.get("route_unresolved_repairs_to_remote", True)
        self.confidence_threshold = router_cfg.get("escalation_confidence_limit", 0.8)
        self.max_repair_retries = router_cfg.get("max_repair_retries", 3)

        super().__init__(model_name="hybrid-ai-orchestrator", temperature=0.0)

    @property
    def remote_provider(self) -> BaseLLMProvider:
        """Returns the primary enterprise remote provider (Azure OpenAI)."""
        return self.azure_provider

    def _load_config(self, path: str) -> dict:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return yaml.safe_load(f) or {}
            except Exception:
                return {}
        return {}

    def get_active_provider(self, task_type: str = "design") -> BaseLLMProvider:
        """
        Determines the LLM provider based on routing mode and task complexity:
        - Basic tasks ("classify", "basic", "ingest", "summary"): Route to Ollama.
        - High-end & main tasks ("design", "silver", "gold", "repair_escalation", "explain"): Route to Azure OpenAI.
        - Dedicated provider mode: Use the selected provider (Gemini, Claude, ChatGPT, Ollama, Azure).
        """
        is_basic_task = task_type in ("classify", "basic", "ingest", "summary", "summarize")

        # 1. Check for explicit single-provider mode
        if self.mode == "gemini" and self.gemini_provider.is_configured():
            return self.gemini_provider
        elif self.mode == "claude" and self.anthropic_provider.is_configured():
            return self.anthropic_provider
        elif self.mode == "chatgpt" and self.openai_provider.is_configured():
            return self.openai_provider
        elif self.mode == "ollama" and (self.local_provider.is_available() or os.getenv("OLLAMA_API_KEY")):
            return self.local_provider
        elif self.mode == "azure" and self.azure_provider.is_configured():
            return self.azure_provider
        elif self.mode == "dedicated":
            m = self.active_model_override or ""
            if m.startswith("claude") and self.anthropic_provider.is_configured():
                return self.anthropic_provider
            elif m.startswith("gemini") and self.gemini_provider.is_configured():
                return self.gemini_provider
            elif (m.startswith("gpt") or m.startswith("o1") or m.startswith("o3")) and self.azure_provider.is_configured():
                return self.azure_provider
            elif (m.startswith("llama") or m.startswith("mistral") or m.startswith("qwen")):
                return self.local_provider
            elif self.anthropic_provider.is_configured():
                return self.anthropic_provider
            elif self.azure_provider.is_configured():
                return self.azure_provider

        # 2. Tiered Mode (Default): Ollama for basic, Azure / Selected High-End for high-end
        if is_basic_task:
            # Use Ollama for basic tasks
            if self.local_provider.is_available() or os.getenv("OLLAMA_API_KEY"):
                return self.local_provider
            # If Ollama is offline, fall back to Azure OpenAI
            if self.azure_provider.is_configured():
                return self.azure_provider
        else:
            # High-end & main tasks:
            # If user selected a specific high-end frontier model override in tiered mode:
            m = self.active_model_override or ""
            if m.startswith("claude") and self.anthropic_provider.is_configured():
                return self.anthropic_provider
            if m.startswith("gemini") and self.gemini_provider.is_configured():
                return self.gemini_provider
            if self.azure_provider.is_configured():
                return self.azure_provider
            # Fallbacks if Azure not configured
            if self.gemini_provider.is_configured():
                return self.gemini_provider
            if self.anthropic_provider.is_configured():
                return self.anthropic_provider
            if self.openai_provider.is_configured():
                return self.openai_provider
            if self.local_provider.is_available():
                return self.local_provider

        # Default fallback
        return self.azure_provider

    def generate_text(self, prompt: str, system_prompt: str = "", task_type: str = "design") -> str:
        provider = self.get_active_provider(task_type)
        try:
            return provider.generate_text(prompt, system_prompt=system_prompt)
        except Exception as e:
            # If basic task failed on Ollama, try Azure
            if task_type in ("classify", "basic", "ingest") and self.azure_provider.is_configured():
                return self.azure_provider.generate_text(prompt, system_prompt=system_prompt)
            # If Azure failed, try local fallback
            if self.local_provider.is_available():
                return self.local_provider.generate_text(prompt, system_prompt=system_prompt)
            raise e

    def generate_structured(
        self, prompt: str, response_model: Type[T], system_prompt: str = "", task_type: str = "design"
    ) -> T:
        provider = self.get_active_provider(task_type)
        try:
            return provider.generate_structured(prompt, response_model, system_prompt=system_prompt)
        except Exception as e:
            # If Ollama failed on basic structured task, escalate to Azure OpenAI
            if task_type in ("classify", "basic", "ingest") and self.azure_provider.is_configured():
                return self.azure_provider.generate_structured(prompt, response_model, system_prompt=system_prompt)
            raise e

    def explain(self, question: str, context: Optional[Dict[str, Any]] = None) -> str:
        """
        Routes high-end explanations and Kimball architectural queries to Azure OpenAI (or active remote provider).
        Falls back to local Ollama or ASD-STE100 reference explanations when offline.
        """
        ctx = context if context is not None else {}
        provider = self.get_active_provider(task_type="explain")

        if provider.is_configured() if hasattr(provider, "is_configured") else provider.is_available():
            try:
                return provider.explain(question, ctx)
            except Exception as e:
                # If remote call fails, try local Ollama
                if self.local_provider.is_available():
                    try:
                        return self.local_provider.explain(question, ctx)
                    except Exception:
                        pass
                return self._offline_architectural_explanation(question, ctx, remote_err=str(e))

        return self._offline_architectural_explanation(question, ctx)

    def _offline_architectural_explanation(
        self, question: str, context: Dict[str, Any], remote_err: Optional[str] = None
    ) -> str:
        """Deterministic, ASD-STE100 compliant architectural rationale when offline."""
        q_lower = question.lower()

        if "shipto" in q_lower or "scd" in q_lower or "type 2" in q_lower or "dimshipto" in q_lower:
            return (
                "### Architectural Rationale: DimShipTo as SCD Type 2\n\n"
                "- **Business Requirement**: Ship-to delivery addresses and facility regions change over time while past invoices must retain the delivery address effective at the moment of shipping.\n"
                "- **Kimball Dimensional Pattern**: Slowly Changing Dimension (SCD) Type 2.\n"
                "- **Audit Columns Injected**:\n"
                "  - `row_effective_date`: Start timestamp of the address record validity.\n"
                "  - `row_expiration_date`: End timestamp (or high-water `9999-12-31`).\n"
                "  - `is_current`: Boolean flag (`TRUE` for active version, `FALSE` for superseded versions).\n"
                "- **Contrast with DimCustomer (BillTo)**: DimCustomer is modeled as SCD Type 1 because credit limits, customer payment terms, and status reflect current master agreements without requiring historical address tracking."
            )

        if "point-in-time" in q_lower or "join" in q_lower or "factinvoiceline" in q_lower or "pit" in q_lower:
            return (
                "### Architectural Rationale: Point-in-Time Join in FactInvoiceLine\n\n"
                "- **Dimension Joining Rule**: When `FactInvoiceLine` joins to `DimShipTo` (SCD Type 2), it must not join only on the natural business key (`ship_to_code`), because multiple surrogate versions may exist.\n"
                "- **SQL Point-in-Time Join Clause**:\n"
                "  ```sql\n"
                "  LEFT JOIN DimShipTo dim\n"
                "    ON fact.source_system_code = dim.source_system_code\n"
                "   AND fact.ship_to_code = dim.ship_to_code\n"
                "   AND fact.invoice_date >= dim.row_effective_date\n"
                "   AND fact.invoice_date < dim.row_expiration_date\n"
                "  ```\n"
                "- **Benefit**: Guarantees zero Cartesian fans and links each invoice line to the exact facility state at transaction time."
            )

        if "asd-ste100" in q_lower or "simplified" in q_lower or "english" in q_lower:
            return (
                "### Architectural Rule: ASD-STE100 Compliance\n\n"
                "- **Principle**: Technical documentation and transformation descriptions adhere to Simplified Technical English (ASD-STE100).\n"
                "- **Rules Enforced**:\n"
                "  1. Keep sentences short (under 20 words per procedural instruction).\n"
                "  2. Use active voice only (e.g., 'Extract source columns' rather than 'Source columns are extracted').\n"
                "  3. Use standard technical verbs: *Extract*, *Conform*, *Transform*, *Load*, *Validate*.\n"
                "  4. Avoid unapproved ambiguity words (e.g., 'etc.', 'as appropriate', 'various')."
            )

        note = ""
        if remote_err:
            note = f"\n\n*(Note: Live query status: {remote_err}. Ensure valid API credentials in .env).* "

        return (
            "### Medallion Lakehouse Architecture Analysis\n\n"
            "- **Bronze Layer**: Preserves raw immutable source tables (`BILLTO`, `SHIPTO`, `INVLIN`) with full audit metadata (`_ingest_timestamp`, `_source_file`, `_row_hash`).\n"
            "- **Silver Layer**: Cleanses data, maps legacy types (AS/400 `DECIMAL(7,0)` to ISO `BIGINT`), and synthesizes conformed natural keys (`ST-AS400_ERP_SALES-<ID>`).\n"
            "- **Gold Layer**: Delivers Kimball star schema with Dimensions (`DimCustomer`, `DimShipTo`, `DimDate`) and Fact (`FactInvoiceLine`) with surrogate integer keys and point-in-time joins.\n"
            "- **D6 Freeze Policy**: Requires explicit Architect and Importer reviews with zero unreviewed rows before freezing."
            + note
        )
