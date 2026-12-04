"""Tests for Azure OpenAI Provider Adapter and Security Policies."""

import os
import unittest
from unittest.mock import MagicMock, patch
from pydantic import BaseModel
from src.providers.azure_provider import AzureOpenAIProvider, sanitize_payload_for_remote


class MockSchema(BaseModel):
    table_name: str
    target_layer: str
    confidence: float


class TestAzureProvider(unittest.TestCase):

    def test_is_configured_true_and_false(self):
        # False when env vars missing
        with patch.dict(os.environ, {}, clear=True):
            prov = AzureOpenAIProvider(azure_endpoint=None)
            self.assertFalse(prov.is_configured())

        # True when both endpoint and key present
        with patch.dict(
            os.environ,
            {
                "AZURE_OPENAI_API_KEY": "test-key-123",
                "AZURE_OPENAI_ENDPOINT": "https://test-resource.openai.azure.com/"
            },
            clear=True
        ):
            prov = AzureOpenAIProvider()
            self.assertTrue(prov.is_configured())
            self.assertEqual(prov.endpoint, "https://test-resource.openai.azure.com/")
            self.assertEqual(prov.api_key, "test-key-123")

    def test_sanitization_removes_sample_values(self):
        """Data Security Rule Section 12.3: Never leak sample values to remote provider."""
        raw_context = {
            "table_name": "CUST_BT",
            "columns": ["BTCUST", "BTNAME"],
            "sample_values": ["10001", "ACME Corp"],
            "nested": {
                "sample_data": [1, 2, 3],
                "description": "Clean description"
            }
        }
        sanitized = sanitize_payload_for_remote(raw_context)
        self.assertNotIn("sample_values", sanitized)
        self.assertNotIn("sample_data", sanitized["nested"])
        self.assertEqual(sanitized["table_name"], "CUST_BT")
        self.assertEqual(sanitized["nested"]["description"], "Clean description")

    @patch("src.providers.azure_provider.AzureOpenAI")
    def test_generate_text_mocked(self, mock_azure_client_cls):
        mock_client = MagicMock()
        mock_azure_client_cls.return_value = mock_client

        mock_choice = MagicMock()
        mock_choice.message.content = "Silver design approved."
        mock_response = MagicMock()
        mock_response.choices = [mock_choice]
        mock_client.chat.completions.create.return_value = mock_response

        with patch.dict(
            os.environ,
            {"AZURE_OPENAI_API_KEY": "test-key", "AZURE_OPENAI_ENDPOINT": "https://test.openai.azure.com/"}
        ):
            provider = AzureOpenAIProvider()
            res = provider.generate_text("Design Silver layer", system_prompt="You are an architect.")
            self.assertEqual(res, "Silver design approved.")
            mock_client.chat.completions.create.assert_called_once()

    @patch("src.providers.azure_provider.AzureOpenAI")
    def test_generate_structured_mocked(self, mock_azure_client_cls):
        mock_client = MagicMock()
        mock_azure_client_cls.return_value = mock_client

        # Mock parse completion
        mock_parsed = MockSchema(table_name="DimCustomer", target_layer="Gold", confidence=0.98)
        mock_choice = MagicMock()
        mock_choice.message.parsed = mock_parsed
        mock_response = MagicMock()
        mock_response.choices = [mock_choice]
        mock_client.beta.chat.completions.parse.return_value = mock_response

        with patch.dict(
            os.environ,
            {"AZURE_OPENAI_API_KEY": "test-key", "AZURE_OPENAI_ENDPOINT": "https://test.openai.azure.com/"}
        ):
            provider = AzureOpenAIProvider()
            res = provider.generate_structured("Design DimCustomer", MockSchema)
            self.assertEqual(res.table_name, "DimCustomer")
            self.assertEqual(res.target_layer, "Gold")
            self.assertAlmostEqual(res.confidence, 0.98)

    @patch.object(AzureOpenAIProvider, "generate_text")
    def test_explain_mocked(self, mock_generate_text):
        mock_generate_text.return_value = "ShipTo is Type 2 to preserve historical customer association."

        with patch.dict(
            os.environ,
            {"AZURE_OPENAI_API_KEY": "test-key", "AZURE_OPENAI_ENDPOINT": "https://test.openai.azure.com/"}
        ):
            provider = AzureOpenAIProvider()
            ans = provider.explain("Why is ShipTo Type 2?", {"table": "SlvShipTo"})
            self.assertIn("Type 2", ans)
            mock_generate_text.assert_called_once()


if __name__ == "__main__":
    unittest.main()

