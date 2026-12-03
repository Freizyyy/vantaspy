from __future__ import annotations

import logging
import re
import secrets
import time
from typing import Any

import aiohttp

from config import Settings

logger = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=15)
MIN_AMOUNTS: dict[str, float] = {}
PAID_VALUES = {
    "paid",
    "success",
    "succeeded",
    "completed",
    "complete",
    "done",
}


class NicePayError(RuntimeError):
    pass


def new_order_id(user_id: int) -> str:
    return f"vsp{user_id}-{int(time.time())}-{secrets.token_hex(3)}"


def parse_minimum(message: str) -> float | None:
    """Достаёт минимальную сумму из ответа NicePay «больше чем 250 RUB. [25000]»."""
    match = re.search(r"\[\s*(\d+)\s*\]", message or "")
    if match:
        return int(match.group(1)) / 100
    match = re.search(r"(\d+(?:[.,]\d+)?)\s*(RUB|USD)", message or "", re.IGNORECASE)
    if match:
        return float(match.group(1).replace(",", "."))
    return None


def _session(session: aiohttp.ClientSession | None) -> aiohttp.ClientSession:
    return session or aiohttp.ClientSession(timeout=TIMEOUT, trust_env=True)


def min_amount_note(currency: str) -> str:
    minimum = MIN_AMOUNTS.get(currency.upper())
    if minimum is None:
        return ""
    text = f"{minimum:.0f}" if minimum.is_integer() else f"{minimum:.2f}"
    return text.replace(".", ",") + (" ₽" if currency.upper() == "RUB" else " $")


def amount_allowed(currency: str, amount: float) -> bool:
    minimum = MIN_AMOUNTS.get(currency.upper())
    return minimum is None or amount >= minimum


def extract_paid(payload: Any) -> bool | None:
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    if not isinstance(data, dict):
        data = payload
    for key in ("result", "payment_status", "state", "status"):
        if key in data:
            value = str(data[key]).strip().lower()
            if value in PAID_VALUES:
                return True
            if value:
                return False
    return None


def _extract_link(payload: dict[str, Any]) -> str | None:
    for key in ("link", "payment_link", "payment_url", "url"):
        value = payload.get(key)
        if isinstance(value, str) and value.startswith("http"):
            return value
    data = payload.get("data")
    if isinstance(data, dict):
        return _extract_link(data)
    return None


async def create_payment(
    config: Settings,
    order_id: str,
    customer: int,
    amount: float,
    currency: str,
    session: aiohttp.ClientSession | None = None,
) -> tuple[str, str]:
    if not amount_allowed(currency, amount):
        raise NicePayError(
            f"Сумма ниже минимума NicePay: нужно от {min_amount_note(currency)}"
        )
    url = f"{config.nicepay_api_base.rstrip('/')}/public/api/payment"
    body = {
        "merchant_id": config.nicepay_merchant_id,
        "secret": config.nicepay_secret,
        "order_id": order_id,
        "customer": str(customer),
        "amount": str(int(round(amount * 100))),
        "currency": currency.upper(),
    }
    own = session is None
    session = _session(session)
    try:
        async with session.post(url, json=body) as response:
            text = await response.text()
            if response.status >= 400:
                raise NicePayError(f"HTTP {response.status}: {text[:300]}")
            try:
                payload = await response.json(content_type=None)
            except Exception as error:
                raise NicePayError(f"Некорректный ответ: {text[:300]}") from error
    finally:
        if own:
            await session.close()
    if not isinstance(payload, dict) or payload.get("status") == "error":
        message = ""
        if isinstance(payload, dict):
            data = payload.get("data")
            if isinstance(data, dict):
                message = str(data.get("message", ""))
            else:
                message = str(data or "")
        raise NicePayError(message or f"Ошибка ответа: {str(payload)[:300]}")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    link = _extract_link(payload)
    payment_id = data.get("payment_id") or data.get("id")
    if not link or not payment_id:
        raise NicePayError(f"В ответе нет ссылки или payment_id: {str(payload)[:300]}")
    return link, str(payment_id)


async def check_payment(
    config: Settings,
    payment_id: str,
    session: aiohttp.ClientSession | None = None,
) -> bool | None:
    url = f"{config.nicepay_api_base.rstrip('/')}/public/api/paymentInfo"
    body = {
        "merchant_id": config.nicepay_merchant_id,
        "secret": config.nicepay_secret,
        "payment": payment_id,
    }
    own = session is None
    session = _session(session)
    try:
        async with session.post(url, json=body) as response:
            if response.status >= 400:
                logger.warning("NicePay paymentInfo HTTP %s", response.status)
                return None
            payload = await response.json(content_type=None)
    except (aiohttp.ClientError, ValueError) as error:
        logger.warning("NicePay paymentInfo failed: %s", error)
        return None
    finally:
        if own:
            await session.close()
    if not isinstance(payload, dict) or payload.get("status") == "error":
        logger.warning("NicePay paymentInfo error: %s", str(payload)[:200])
        return None
    return extract_paid(payload)
