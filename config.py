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
    admin_ids: str = "1873285634"
    db_path: Path = Path("data/sentry.db")
    timezone: str = "UTC"
    log_level: str = "INFO"

    trial_days: int = 3
    subscription_days: int = 30
    price_stars: int = 100
    referral_days: int = 3
    promo_code: str = "NUKUTA_LOX67"

    nicepay_merchant_id: str = ""
    nicepay_secret: str = ""
    nicepay_amount: float = 0.0
    nicepay_currency: str = "RUB"
    nicepay_api_base: str = "https://nicepay.io"
    nicepay_status_url: str = ""

    @property
    def nicepay_enabled(self) -> bool:
        return bool(
            self.nicepay_merchant_id
            and self.nicepay_secret
            and self.nicepay_amount > 0
        )

    @property
    def card_price_label(self) -> str:
        amount = self.nicepay_amount
        text = f"{amount:.0f}" if amount == int(amount) else f"{amount:.2f}"
        return f"{text} {self.nicepay_currency}"

    @property
    def admin_user_ids(self) -> set[int]:
        ids: set[int] = set()
        for part in self.admin_ids.replace(";", ",").split(","):
            part = part.strip()
            if part.isdigit():
                ids.add(int(part))
        return ids


@lru_cache
def get_settings() -> Settings:
    return Settings()
