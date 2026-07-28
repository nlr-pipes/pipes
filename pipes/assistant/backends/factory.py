from langchain_core.language_models import BaseChatModel


def get_llm_for_backend(backend_name: str) -> BaseChatModel:
    """Return a configured LangChain LLM for the given backend name.

    To add a new backend, create pipes/assistant/backends/<name>.py
    exposing get_llm() -> BaseChatModel, then add a branch here.
    """
    if backend_name == 'AZURE_OPENAI':
        from pipes.assistant.backends.azure_openai import get_llm
        return get_llm()
    raise ValueError(
        f"Unknown PIPES_ASSISTANT_BACKEND: '{backend_name}'. "
        "Supported: AZURE_OPENAI"
    )
