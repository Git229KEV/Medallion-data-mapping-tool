"""
Verification test for Claude AI Agent integration with updated models:
- Claude Fable 5.1 (claude-fable-5-1)
- Claude Opus 5.5 (claude-opus-5-5)
- Claude Sonnet 5.5 (claude-sonnet-5-5)
- Claude Haiku 5.5 (claude-haiku-5-5)
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

from src.providers.anthropic_provider import AnthropicProvider
from src.providers.router import ProviderRouter, SUPPORTED_MODELS


def test_updated_claude_models_catalog():
    claude_models = SUPPORTED_MODELS["claude"]
    model_ids = [m["id"] for m in claude_models]
    model_names = [m["name"] for m in claude_models]

    assert "claude-fable-5-1" in model_ids, "Missing claude-fable-5-1"
    assert "claude-opus-5-5" in model_ids, "Missing claude-opus-5-5"
    assert "claude-sonnet-5-5" in model_ids, "Missing claude-sonnet-5-5"
    assert "claude-haiku-5-5" in model_ids, "Missing claude-haiku-5-5"

    assert "Claude Fable 5.1" in model_names
    assert "Claude Opus 5.5" in model_names
    assert "Claude Sonnet 5.5" in model_names
    assert "Claude Haiku 5.5" in model_names

    print("PASS: Updated Claude models catalog verified successfully:")
    for m in claude_models:
        print(f"  • {m['name']} (ID: {m['id']}) - Tier: {m['tier']}")


def test_claude_provider_instantiation():
    for mid in ["claude-fable-5-1", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]:
        p = AnthropicProvider(model_name=mid)
        assert p.model_name == mid
        assert p.is_configured() is True
        assert p.temperature == 0.0
    print("PASS: All 4 updated Claude models instantiate with temperature=0.0 and active key.")


def test_claude_router_active():
    os.environ["AI_ROUTING_MODE"] = "claude"
    os.environ["ANTHROPIC_MODEL"] = "claude-sonnet-5-5"
    os.environ.pop("ACTIVE_AI_MODEL", None)
    router = ProviderRouter()
    active_prov = router.get_active_provider(task_type="gold")
    assert isinstance(active_prov, AnthropicProvider)
    assert active_prov.model_name == "claude-sonnet-5-5"
    print("PASS: ProviderRouter active provider is Claude Sonnet 5.5.")


if __name__ == "__main__":
    test_updated_claude_models_catalog()
    test_claude_provider_instantiation()
    test_claude_router_active()
    print("\nALL UPDATED CLAUDE MODELS VERIFIED SUCCESSFULLY!")
