from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings, read from environment variables prefixed with MARKREGISTER_."""

    model_config = SettingsConfigDict(env_prefix="MARKREGISTER_", env_file=".env")

    app_name: str = "markregister"
    environment: str = "local"
    database_url: str = "postgresql+psycopg://markregister:markregister@127.0.0.1:5433/markregister"
    db_connect_timeout_s: int = 3


@lru_cache
def get_settings() -> Settings:
    return Settings()
