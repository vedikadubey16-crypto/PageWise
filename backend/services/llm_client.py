"""Groq LLM client factory and safe invocation helpers."""

from typing import TYPE_CHECKING, Any, Sequence

from backend.config import get_settings

if TYPE_CHECKING:
    from langchain_core.messages import BaseMessage
    from langchain_groq import ChatGroq


class LLMConfigurationError(RuntimeError):
    """Raised when the Groq API key is missing or invalidly configured."""


class LLMInvocationError(RuntimeError):
    """Raised when the Groq API call fails at runtime."""


def get_chat_llm(temperature: float | None = None) -> "ChatGroq":
    """Create a configured ChatGroq instance from environment settings."""
    settings = get_settings()
    if not settings.is_groq_configured:
        raise LLMConfigurationError(
            "GROQ_API_KEY is not configured. Set a valid GROQ_API_KEY in your .env file."
        )

    from langchain_groq import ChatGroq

    effective_temp = settings.llm_temperature if temperature is None else temperature
    return ChatGroq(
        api_key=settings.groq_api_key,
        model=settings.groq_model,
        temperature=effective_temp,
    )


def extract_message_text(response: Any) -> str:
    """Extract clean text from a LangChain AIMessage or string response."""
    if isinstance(response, str):
        return response.strip()
    content = getattr(response, "content", "")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
        return "\n".join(parts).strip()
    return str(content).strip()


def invoke_llm(llm: Any, messages: Sequence["BaseMessage"]) -> str:
    """Invoke a LangChain chat model with structured error wrapping."""
    try:
        response = llm.invoke(list(messages))
        return extract_message_text(response)
    except LLMConfigurationError:
        raise
    except Exception as exc:
        raise LLMInvocationError(f"Groq LLM request failed: {exc}") from exc
