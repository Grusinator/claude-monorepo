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
    # Host names the app answers to (comma separated). The LAN host is added automatically.
    allowed_hosts: str = "localhost,127.0.0.1"
    # The name or IP phones use on the farm wifi, e.g. 192.168.32.8 or mark.wsh-it.dk.
    lan_host: str = "mark.lan"

    def host_names(self) -> list[str]:
        names = [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]
        return [*names, self.lan_host] if self.lan_host else names


@lru_cache
def get_settings() -> Settings:
    return Settings()
