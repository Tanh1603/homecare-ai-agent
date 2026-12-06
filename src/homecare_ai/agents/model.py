from pydantic_ai.models import Model
from pydantic_ai.models.ollama import OllamaModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.ollama import OllamaProvider
from pydantic_ai.providers.openai import OpenAIProvider

from homecare_ai.config import Settings


def create_model(settings: Settings) -> Model:
    host = settings.llm_base_url.host
    base_url = str(settings.llm_base_url)

    if not settings.llm_allow_remote:
        if host not in {
            "localhost",
            "127.0.0.1",
            "host.docker.internal",
        }:
            raise ValueError("Remote LLM is disabled")

    api_key = (
        settings.llm_api_key.get_secret_value()
        if settings.llm_api_key
        else None
    )

    match settings.llm_provider:
        case "ollama":
            return OllamaModel(
                settings.llm_model,
                provider=OllamaProvider(
                    base_url=base_url,
                    api_key=api_key,
                ),
            )

        case "openai-compatible":
            if not api_key:
                raise ValueError("LLM_API_KEY is required")

            return OpenAIChatModel(
                settings.llm_model,
                provider=OpenAIProvider(
                    base_url=base_url,
                    api_key=api_key,
                ),
            )

        case _:
            raise ValueError("Unsupported LLM provider")