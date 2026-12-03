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
    nicepay_amount: float = 100.0
    nicepay_currency: str = "RUB"
    nicepay_amount_usd: float = 1.5
    nicepay_api_base: str = "https://nicepay.io"

    @property
    def nicepay_enabled(self) -> bool:
        merchant_ready = bool(self.nicepay_merchant_id and self.nicepay_secret)
        return merchant_ready and bool(self.card_prices)

    @staticmethod
    def _price_text(amount: float) -> str:
        text = f"{amount:.0f}" if float(amount).is_integer() else f"{amount:.2f}"
        return text.replace(".", ",")

    @property
    def card_prices(self) -> list[tuple[str, float, str]]:
        prices: list[tuple[str, float, str]] = []
        if self.nicepay_amount > 0:
            prices.append(
                (
                    "rub",
                    self.nicepay_amount,
                    f"{self._price_text(self.nicepay_amount)} ₽",
                )
            )
        if self.nicepay_amount_usd > 0:
            prices.append(
                (
                    "usd",
                    self.nicepay_amount_usd,
                    f"${self._price_text(self.nicepay_amount_usd)}",
                )
            )
        return prices

    def card_price(self, code: str) -> tuple[str, float, str] | None:
        for price_code, amount, label in self.card_prices:
            if price_code == code:
                currency = "USD" if code == "usd" else self.nicepay_currency
                return currency, amount, label
        return None

    @property
    def card_price_label(self) -> str:
        prices = self.card_prices
        return prices[0][2] if prices else ""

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
