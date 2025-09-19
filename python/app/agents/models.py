from dataclasses import dataclass
from typing import Optional, Dict, Any
from ..core.config import settings


@dataclass
class ModelSpec:
    provider: str  # "openai" | "anthropic" | "google"
    name: str  # e.g., "gpt-4o-mini", "claude-3-5-sonnet-latest", "gemini-1.5-pro"
    temperature: float = None
    max_tokens: Optional[int] = None
    extra: Dict[str, Any] = None

    def __post_init__(self):
        if self.temperature is None:
            self.temperature = settings.temperature
        if self.max_tokens is None:
            self.max_tokens = settings.max_tokens


def make_llm(spec: ModelSpec):
    """Create a LangChain LLM instance based on the model specification."""
    provider = spec.provider.lower()
    # Accept "gemini" as an alias for "google" (langchain_google_genai)
    if provider == "gemini":
        provider = "google"

    # Base kwargs for all providers
    kw = {"temperature": spec.temperature}
    if spec.extra:
        kw.update(spec.extra)

    if provider == "openai":
        from langchain_openai import ChatOpenAI

        if spec.max_tokens is not None:
            kw["max_tokens"] = spec.max_tokens
        return ChatOpenAI(model=spec.name, api_key=settings.openai_api_key, **kw)

    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        if spec.max_tokens is not None:
            kw["max_tokens"] = spec.max_tokens
        return ChatAnthropic(model=spec.name, api_key=settings.anthropic_api_key, **kw)

    if provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI

        if spec.max_tokens is not None:
            kw["max_output_tokens"] = spec.max_tokens

        # Improve Gemini behavior:
        # - Convert SystemMessage into the first user turn to avoid "contents is not specified" and empty replies.
        # - Prefer a plain text mime type to reduce structured-output quirks.
        # - Relax safety to reduce false-positive blocking of benign automation prompts.
        kw["convert_system_message_to_human"] = True
        kw["response_mime_type"] = "text/plain"
        try:
            from google.generativeai.types import HarmCategory, HarmBlockThreshold  # type: ignore
            kw["safety_settings"] = {
                HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_SEXUAL_CONTENT: HarmBlockThreshold.BLOCK_NONE,
                HarmCategory.HARM_CATEGORY_VIOLENCE: HarmBlockThreshold.BLOCK_NONE,
            }
        except Exception:
            # If google-generativeai isn't available at import-time, skip safety tuning.
            pass

        return ChatGoogleGenerativeAI(
            model=spec.name,
            api_key=settings.google_api_key,
            **kw,
        )

    raise ValueError(f"Unknown provider: {spec.provider}")


def get_default_model_spec() -> ModelSpec:
    """Get the default model specification based on settings."""
    provider = settings.ai_provider.lower()
    # Normalize alias
    if provider == "gemini":
        provider = "google"

    if provider == "openai":
        return ModelSpec(provider="openai", name=settings.openai_model)
    elif provider == "anthropic":
        return ModelSpec(provider="anthropic", name=settings.claude_model)
    elif provider == "google":
        return ModelSpec(provider="google", name=settings.gemini_model)
    else:
        raise ValueError(f"Unsupported AI provider: {provider}")
