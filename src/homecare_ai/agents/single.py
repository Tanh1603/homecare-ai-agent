from pydantic_ai import Agent

from homecare_ai.agents.model import create_model
from homecare_ai.config import get_settings


settings = get_settings()
model = create_model(settings)

agent = Agent(
    model,
    instructions="You are HomeCare Assistant.",
    model_settings={
        "temperature": settings.llm_temperature,
        "max_tokens": settings.llm_max_output_tokens,
        "timeout": settings.llm_timeout_seconds,
    },
    retries=settings.llm_retries,
)