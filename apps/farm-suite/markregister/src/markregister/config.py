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
    # The role the web app works as (migration 0017): not a superuser, so the database keeps each
    # farm's data apart (row-level security). Empty: the login role itself.
    db_app_role: str = "markregister_app"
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
    # Background maps (T1.4). OpenStreetMap needs nothing. The Danish orthophoto comes from
    # Datafordeler with the farm's API key (datafordeler.dk). The app fetches the tiles itself
    # (/kort/luftfoto/...), so the key never reaches a browser.
    # Check it with: markregister tjek-luftfoto
    osm_url: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    datafordeler_api_key: str | None = None
    # Satellite data (V7) from Copernicus Data Space: an OAuth client (client credentials) made in
    # the user's CDSE account. Secret: only in .env. Fetch with: markregister hent-satellit
    cdse_client_id: str | None = None
    plantnet_api_key: str | None = None  # D10: my.plantnet.org, free up to 500 a day
    cdse_client_secret: str | None = None
    # P17: recompute the irrigation plan from DMI every morning at 6 (1 April to 30 September)
    vandingsplan_auto: bool = True

    def map_layers(self) -> list[dict]:
        """Background layers for the map page; the orthophoto only when an API key is set."""
        layers = [
            {
                "navn": "Kort (OpenStreetMap)",
                "url": self.osm_url,
                "maxZoom": 19,
                "attribution": "© OpenStreetMap-bidragydere",
            }
        ]
        if self.datafordeler_api_key:
            layers.insert(
                0,
                {
                    "navn": "Luftfoto (Datafordeler)",
                    "url": "/kort/luftfoto/{z}/{x}/{y}",
                    "maxZoom": 20,
                    "attribution": "Ortofoto © Klimadatastyrelsen / Datafordeler",
                },
            )
        return layers

    def map_image_hosts(self) -> list[str]:
        """Outside hosts the map loads images from (the orthophoto is served by the app itself)."""
        from urllib.parse import urlsplit

        u = urlsplit(self.osm_url)
        return [f"{u.scheme}://{u.netloc}"]

    def host_names(self) -> list[str]:
        names = [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]
        return [*names, self.lan_host] if self.lan_host else names


@lru_cache
def get_settings() -> Settings:
    return Settings()
