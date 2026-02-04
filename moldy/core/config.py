"""Configuration management using pydantic-settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="MOLDY_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Environment
    env: Literal["development", "staging", "production"] = "development"

    # API Settings
    api_host: str = "0.0.0.0"
    api_port: int = 8080
    api_workers: int = 1

    # Database
    database_url: str = "sqlite+aiosqlite:///data/moldy.db"

    # Redis
    redis_url: str = "redis://localhost:6379"

    # Security
    secret_key: str = Field(
        default="development-secret-key-change-in-production",
        description="Secret key for JWT signing",
    )
    access_token_expire_minutes: int = 60
    algorithm: str = "HS256"

    # Docker
    docker_network: str = "moldy-network"
    agent_image: str = "moldy-agent:latest"
    container_memory_limit: str = "2g"  # OpenClaw needs more memory
    container_cpu_limit: float = 0.5

    # Logging
    log_level: str = "INFO"
    audit_log_path: Path = Path("audit_logs")

    # LLM Settings
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    default_llm_provider: Literal["anthropic", "openai"] = "anthropic"
    # OpenClaw model format: provider/model
    default_model: str = "anthropic/claude-sonnet-4-20250514"

    # Security Agent
    security_agent_enabled: bool = True
    loop_detection_threshold: int = 10
    loop_detection_window_seconds: int = 60

    # Telegram Notifications
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    telegram_notifications_enabled: bool = True

    # OAuth Provider Credentials (for service integrations)
    # Google OAuth (Gmail, Drive, Calendar)
    google_client_id: str | None = None
    google_client_secret: str | None = None

    # Slack OAuth
    slack_client_id: str | None = None
    slack_client_secret: str | None = None

    # GitHub OAuth
    github_client_id: str | None = None
    github_client_secret: str | None = None

    # Notion OAuth
    notion_client_id: str | None = None
    notion_client_secret: str | None = None

    @property
    def telegram_configured(self) -> bool:
        """Check if Telegram is properly configured."""
        return bool(self.telegram_bot_token and self.telegram_chat_id)

    @field_validator("audit_log_path", mode="before")
    @classmethod
    def ensure_path(cls, v: str | Path) -> Path:
        return Path(v) if isinstance(v, str) else v

    @property
    def is_development(self) -> bool:
        return self.env == "development"

    @property
    def is_production(self) -> bool:
        return self.env == "production"


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# Convenience alias
settings = get_settings()
