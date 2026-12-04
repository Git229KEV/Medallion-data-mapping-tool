"""Tests for Provider Router and Routing Policies (Azure OpenAI & Ollama)."""

import os
import unittest
from unittest.mock import patch
from src.providers.router import ProviderRouter
from src.providers.ollama_provider import OllamaProvider
from src.providers.azure_provider import AzureOpenAIProvider


class TestRouter(unittest.TestCase):

    def test_router_initialization(self):
        router = ProviderRouter(config_path="config.yaml")
        self.assertTrue(router.route_explanations_to_remote)
        self.assertTrue(router.route_repairs_to_remote)
        self.assertEqual(router.local_provider.base_url, "http://localhost:11434/v1")
        self.assertEqual(router.azure_provider.deployment_name, "gpt-4o")

    def test_router_delegation_when_azure_configured(self):
        with patch.dict(
            os.environ,
            {
                "AZURE_OPENAI_API_KEY": "mock-azure-key",
                "AZURE_OPENAI_ENDPOINT": "https://test-resource.openai.azure.com/"
            },
            clear=True
        ):
            router = ProviderRouter(config_path="config.yaml")

            # Explanations must be routed to Azure OpenAI
            provider = router.get_active_provider(task_type="explain")
            self.assertIsInstance(provider, AzureOpenAIProvider)

            # Escalated repair must be routed to Azure OpenAI
            provider = router.get_active_provider(task_type="repair_escalation")
            self.assertIsInstance(provider, AzureOpenAIProvider)

    def test_router_delegation_default_to_local_when_no_remote_key(self):
        with patch.dict(os.environ, {}, clear=True):
            router = ProviderRouter(config_path="config.yaml")

            # When no remote key, defaults to local
            provider = router.get_active_provider(task_type="design")
            self.assertIsInstance(provider, OllamaProvider)


if __name__ == "__main__":
    unittest.main()
