from app.agent.llm.base import LLMClient, LLMParseOutput, LLMReplyOutput
from app.agent.llm.fake import FakeLLMClient
from app.agent.llm.gemini import GeminiLLMClient
from app.config import Settings


def build_llm_client(settings: Settings) -> LLMClient:
    if settings.llm_provider == "gemini" and settings.llm_api_key.strip():
        return GeminiLLMClient(api_key=settings.llm_api_key.strip(), model=settings.llm_model)
    return FakeLLMClient()


__all__ = [
    "FakeLLMClient",
    "GeminiLLMClient",
    "LLMClient",
    "LLMParseOutput",
    "LLMReplyOutput",
    "build_llm_client",
]
