import os
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, AliasChoices
from typing import Optional


class Settings(BaseSettings):
    # AI Provider Configuration
    ai_provider: str = Field(default="google", description="AI provider to use")

    # OpenAI Configuration
    openai_api_key: Optional[str] = Field(default=None, description="OpenAI API key")
    openai_model: str = Field(default="gpt-4", description="OpenAI model to use")

    # Claude Configuration
    anthropic_api_key: Optional[str] = Field(
        default=None, description="Anthropic API key"
    )
    claude_model: str = Field(
        default="claude-3-5-haiku-latest", description="Claude model to use"
    )

    # Gemini Configuration
    google_api_key: Optional[str] = Field(default=None, description="Google API key")
    gemini_model: str = Field(
        default="gemini-2.5-pro",
        description="Gemini model to use",
        validation_alias=AliasChoices("GEMINI_MODEL", "GOOGLE_API_MODEL", "google_api_model"),
    )

    # Agent Configuration
    max_tokens: int = Field(default=1000, description="Maximum tokens for AI responses")
    temperature: float = Field(default=0.7, description="Temperature for AI responses")

    # UI Automation Configuration
    ui_timeout: float = Field(default=5.0, description="Timeout for UI operations")
    max_ui_depth: int = Field(
        default=10, description="Maximum depth for UI tree traversal"
    )
    max_ui_nodes: int = Field(
        default=1000, description="Maximum nodes to return from UI inspection"
    )
    safe_mode: bool = Field(
        default=False,
        description="Block potentially dangerous key sequences (e.g., Alt+F4)",
    )

    # Action settling / Condition-based waits
    wait_for_idle_after_actions: bool = Field(
        default=True,
        description="After UI actions (focus/click/type), wait until the active window's process CPU usage is idle via pywinauto Application.wait_cpu_usage_lower before proceeding.",
    )
    idle_cpu_threshold: int = Field(
        default=7,
        description="Process CPU usage threshold (percent) considered idle for wait_cpu_usage_lower.",
    )
    idle_wait_timeout: float = Field(
        default=5.0,
        description="Max seconds to wait for process CPU to become idle after actions.",
    )
    send_keys_pause: float = Field(
        default=0.05,
        description="Optional pause (seconds) between keys for pywinauto.keyboard.send_keys to improve reliability.",
    )

    # Conversation History / Summarization
    history_summary_enabled: bool = Field(
        default=True, description="Summarize older conversation turns before LLM calls"
    )
    history_summary_keep_messages: int = Field(
        default=20, description="Keep at most this many most-recent messages verbatim"
    )
    history_summary_max_chars: int = Field(
        default=2000, description="Max characters for auto-generated summary chunk"
    )
    history_summary_inspect_compact: bool = Field(
        default=True, description="Force compact content for ui_inspect ToolMessages in history"
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


# Global settings instance
settings = Settings()

# Bridge environment variables for SDKs that read from process env
if settings.openai_api_key and not os.getenv("OPENAI_API_KEY"):
    os.environ["OPENAI_API_KEY"] = settings.openai_api_key
if settings.anthropic_api_key and not os.getenv("ANTHROPIC_API_KEY"):
    os.environ["ANTHROPIC_API_KEY"] = settings.anthropic_api_key
if settings.google_api_key and not os.getenv("GOOGLE_API_KEY"):
    os.environ["GOOGLE_API_KEY"] = settings.google_api_key
