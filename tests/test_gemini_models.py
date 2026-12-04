"""
Verification test for updated Gemini models:
- gemini-4-argon
- gemini-3.8-flash
- gemini-3.6-flash
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.providers.gemini_provider import GeminiProvider
from src.providers.router import ProviderRouter, SUPPORTED_MODELS


def test_gemini_models_catalog():
    gemini_models = SUPPORTED_MODELS["gemini"]
    model_ids = [m["id"] for m in gemini_models]
    model_names = [m["name"] for m in gemini_models]

    assert "gemini-4-argon" in model_ids, "Missing gemini-4-argon"
    assert "gemini-3.8-flash" in model_ids, "Missing gemini-3.8-flash"
    assert "gemini-3.6-flash" in model_ids, "Missing gemini-3.6-flash"

    print("PASS: Updated Gemini models catalog verified successfully:")
    for m in gemini_models:
        print(f"  • {m['name']} (ID: {m['id']}) - Tier: {m['tier']}")


def test_gemini_provider_instantiation():
    for mid in ["gemini-4-argon", "gemini-3.8-flash", "gemini-3.6-flash"]:
        p = GeminiProvider(model_name=mid)
        assert p.model_name == mid
        assert p.temperature == 0.0
    print("PASS: All 3 updated Gemini models instantiate properly with temperature=0.0.")


def test_gemini_router():
    os.environ["AI_ROUTING_MODE"] = "gemini"
    os.environ["GEMINI_MODEL"] = "gemini-4-argon"
    os.environ["GEMINI_API_KEY"] = "mock-key-for-test"
    router = ProviderRouter()
    active_prov = router.get_active_provider(task_type="gold")
    assert isinstance(active_prov, GeminiProvider)
    assert active_prov.model_name == "gemini-4-argon"
    print("PASS: ProviderRouter delegates to Gemini 4 Argon when AI_ROUTING_MODE='gemini'.")


if __name__ == "__main__":
    test_gemini_models_catalog()
    test_gemini_provider_instantiation()
    test_gemini_router()
    print("\nALL UPDATED GEMINI MODELS VERIFIED SUCCESSFULLY!")

