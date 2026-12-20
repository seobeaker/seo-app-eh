"""App settings, read from environment variables / the .env file."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(ROOT / ".env", ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    # DataForSEO credentials (https://app.dataforseo.com/api-access). Never sent to the browser.
    dataforseo_login: str = ""
    dataforseo_password: str = ""
    dataforseo_base_url: str = "https://api.dataforseo.com/v3"

    # Serve built-in sample responses instead of calling the API (no credentials, no cost).
    dataforseo_mock: bool = False
    mock_delay_s: float = 0.35

    # Storage: API cache, spend log and past checks (SQLite).
    database_path: str = str(ROOT / "data" / "app.db")
    # Labs answers are reused for this many days (Labs data itself only changes about monthly).
    cache_ttl_days: int = 7

    # Spend control (USD). 0 = no cap.
    daily_spend_cap_usd: float = 2.0

    # Batches
    max_urls_per_batch: int = 200
    # Keywords fetched per URL (Labs returns them sorted by volume). Max 1000. More = slightly higher cost.
    ranked_keywords_limit: int = 200
    # Requests in flight at once. Labs allows ~30 simultaneous; the live SERP API is slower, keep it lower.
    labs_concurrency: int = 6
    serp_concurrency: int = 3
    # How deep the live check looks (results). 100 = top 100.
    serp_depth: int = 100
    serp_device: str = "desktop"

    # Rough price model, used only for the estimate shown before a run (https://dataforseo.com/pricing).
    # The real cost of every call is read from the API response, logged and shown after the run.
    price_labs_per_task: float = 0.01
    price_labs_per_item: float = 0.0001
    price_serp_live_per_page: float = 0.002   # one page = 10 results; depth 100 = 10 pages

    # Defaults for the UI
    default_country_iso: str = "AU"
    default_language_code: str = "en"

    cors_origins: str = "http://localhost:5178"


@lru_cache
def get_settings() -> Settings:
    return Settings()
