import os
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from typing import Optional


class Settings(BaseSettings):
    # AI Provider Configuration
    ai_provider: str = Field(default="openai", description="AI provider to use")

    # OpenAI Configuration
    openai_api_key: Optional[str] = Field(default=None, description="OpenAI API key")
    openai_model: str = Field(default="gpt-4", description="OpenAI model to use")

    # Claude Configuration
    anthropic_api_key: Optional[str] = Field(
        default=None, description="Anthropic API key"
    )
    claude_model: str = Field(
        default="claude-3-sonnet-20240229", description="Claude model to use"
    )

    # Gemini Configuration
    google_api_key: Optional[str] = Field(default=None, description="Google API key")
    gemini_model: str = Field(
        default="gemini-2.5-flash-lite", description="Gemini model to use"
    )

    # Agent Configuration
    max_tokens: int = Field(default=1000, description="Maximum tokens for AI responses")
    temperature: float = Field(default=0.7, description="Temperature for AI responses")

    # UI Automation Configuration
    ui_timeout: float = Field(default=5.0, description="Timeout for UI operations")
    max_ui_depth: int = Field(
        default=3, description="Maximum depth for UI tree traversal"
    )
    max_ui_nodes: int = Field(
        default=150, description="Maximum nodes to return from UI inspection"
    )
    safe_mode: bool = Field(
        default=False,
        description="Block potentially dangerous key sequences (e.g., Alt+F4)",
    )

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=False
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
