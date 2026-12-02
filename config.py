from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bot_token: str = Field(min_length=10)
    support_username: str = "VantaSpyHelper"
    db_path: Path = Path("data/sentry.db")
    timezone: str = "UTC"
    log_level: str = "INFO"

    trial_days: int = 3
    subscription_days: int = 30
    price_stars: int = 100
    referral_days: int = 3
    promo_code: str = "NUKUTA_LOX67"


@lru_cache
def get_settings() -> Settings:
    return Settings()
