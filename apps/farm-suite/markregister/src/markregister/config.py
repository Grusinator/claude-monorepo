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
    # Background maps (T1.4). OpenStreetMap needs nothing. Danish orthophoto needs a free token
    # from dataforsyningen.dk; {token}, {z}, {x}, {y} are filled in.
    # Check the URL and token with: markregister tjek-ortofoto
    osm_url: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    dataforsyningen_token: str | None = None
    ortofoto_url: str = (
        "https://api.dataforsyningen.dk/orto_foraar_webm_DAF?service=WMTS&request=GetTile"
        "&version=1.0.0&layer=orto_foraar_webm&style=default&format=image/jpeg"
        "&tileMatrixSet=DFD_GoogleMapsCompatible&tileMatrix={z}&tileRow={y}&tileCol={x}"
        "&token={token}"
    )

    def map_layers(self) -> list[dict]:
        """Background layers for the map page; the orthophoto only when a token is set."""
        layers = [
            {
                "navn": "Kort (OpenStreetMap)",
                "url": self.osm_url,
                "maxZoom": 19,
                "attribution": "© OpenStreetMap-bidragydere",
            }
        ]
        if self.dataforsyningen_token:
            layers.insert(
                0,
                {
                    "navn": "Luftfoto (Dataforsyningen)",
                    "url": self.ortofoto_url.replace("{token}", self.dataforsyningen_token),
                    "maxZoom": 20,
                    "attribution": "Ortofoto © Klimadatastyrelsen / Dataforsyningen",
                },
            )
        return layers

    def map_image_hosts(self) -> list[str]:
        from urllib.parse import urlsplit

        return sorted(
            {
                f"{urlsplit(u).scheme}://{urlsplit(u).netloc}"
                for u in (self.osm_url, self.ortofoto_url)
            }
        )

    def host_names(self) -> list[str]:
        names = [h.strip() for h in self.allowed_hosts.split(",") if h.strip()]
        return [*names, self.lan_host] if self.lan_host else names


@lru_cache
def get_settings() -> Settings:
    return Settings()
