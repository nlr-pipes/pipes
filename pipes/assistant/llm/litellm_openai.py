from django.conf import settings
from langchain_openai import ChatOpenAI


def get_llm():
    return ChatOpenAI(
        base_url=settings.LITELLM_BASE_URL,
        api_key=settings.LITELLM_API_KEY,
        model=settings.LITELLM_MODEL_NAME,
    )
