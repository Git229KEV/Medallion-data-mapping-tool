"""
Base LLM Provider Interface.
Defines common contracts for local Ollama and approved enterprise Azure OpenAI providers.
"""

from abc import ABC, abstractmethod
from typing import Type, TypeVar, Optional, Dict, Any
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class BaseLLMProvider(ABC):
    """Abstract base class for all LLM providers."""

    def __init__(self, model_name: str, temperature: float = 0.0):
        self.model_name = model_name
        self.temperature = temperature

    @abstractmethod
    def generate_text(self, prompt: str, system_prompt: str = "") -> str:
        """Generates plain text response."""
        pass

    @abstractmethod
    def generate_structured(self, prompt: str, response_model: Type[T], system_prompt: str = "") -> T:
        """Generates structured output constrained to a Pydantic model."""
        pass

    @abstractmethod
    def explain(self, question: str, context: Dict[str, Any]) -> str:
        """Produces deep explanation or clarification on a design choice."""
        pass
