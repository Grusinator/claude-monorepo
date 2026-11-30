from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings, read from environment variables prefixed with DEMO_API_."""

    model_config = SettingsConfigDict(env_prefix="DEMO_API_", env_file=".env")

    app_name: str = "demo-api"
    environment: str = "local"
    greeting: str = "Hello"


@lru_cache
def get_settings() -> Settings:
    return Settings()
