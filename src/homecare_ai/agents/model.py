from openai import AsyncOpenAI
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from homecare_ai.config import Settings


def create_model(settings: Settings) -> OpenAIChatModel:

    api_key = (
        settings.llm_api_key.get_secret_value()
        if settings.llm_api_key
        else "ollama-local"
    )

    sdk = AsyncOpenAI(
        base_url=str(settings.llm_base_url),
        api_key=api_key,
        max_retries=0,
        timeout=settings.llm_timeout_seconds,
    )

    return OpenAIChatModel(
        settings.llm_model,
        provider=OpenAIProvider(
            openai_client=sdk,
        ),
    )
