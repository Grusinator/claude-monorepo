from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings, read from environment variables prefixed with MARKREGISTER_."""

    # extra="ignore": .env also holds variables for compose and the tests.
    model_config = SettingsConfigDict(env_prefix="MARKREGISTER_", env_file=".env", extra="ignore")

    app_name: str = "markregister"
    environment: str = "local"
    database_url: str = "postgresql+psycopg://markregister:markregister@127.0.0.1:5433/markregister"
    db_connect_timeout_s: int = 3
    # Fernet key that encrypts TOTP secrets and keys recovery-code hashes.
    # Generate with `uv run markregister ny-noegle`. Required for login.
    secret_key: str | None = None
    # Cookies are always Secure. Browsers accept Secure cookies on http://localhost and 127.0.0.1.
    session_idle_days: int = 30
    session_max_days: int = 90
    login_pending_minutes: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()
