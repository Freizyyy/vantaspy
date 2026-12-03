from __future__ import annotations

import logging
from typing import Any

import aiohttp

from config import Settings

logger = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=15)
PAID_VALUES = {
    "paid",
    "success",
    "succeeded",
    "completed",
    "complete",
    "done",
    "1",
    "true",
    "yes",
}


class NicePayError(RuntimeError):
    pass


def new_order_id(user_id: int) -> str:
    import secrets
    import time

    return f"vsp{user_id}-{int(time.time())}-{secrets.token_hex(3)}"


def _is_paid_value(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in PAID_VALUES


def extract_paid(payload: Any) -> bool | None:
    if isinstance(payload, dict):
        for key in ("status", "state", "payment_status", "paid", "success"):
            if key in payload:
                value = payload[key]
                if key == "paid" and isinstance(value, (bool, int)):
                    return bool(value)
                if _is_paid_value(value):
                    return True
                if isinstance(value, str) and value.strip():
                    return False
        for value in payload.values():
            found = extract_paid(value)
            if found is not None:
                return found
    elif isinstance(payload, list):
        for item in payload:
            found = extract_paid(item)
            if found is not None:
                return found
    return None


def _extract_link(payload: dict[str, Any]) -> str | None:
    for key in ("link", "payment_link", "payment_url", "url"):
        value = payload.get(key)
        if isinstance(value, str) and value.startswith("http"):
            return value
    for value in payload.values():
        if isinstance(value, dict):
            link = _extract_link(value)
            if link:
                return link
    if isinstance(payload.get("data"), list):
        for item in payload["data"]:
            if isinstance(item, dict):
                link = _extract_link(item)
                if link:
                    return link
    return None


async def create_payment(
    config: Settings,
    order_id: str,
    customer: int,
    session: aiohttp.ClientSession | None = None,
) -> str:
    url = f"{config.nicepay_api_base.rstrip('/')}/public/api/payment"
    body = {
        "merchant_id": config.nicepay_merchant_id,
        "secret": config.nicepay_secret,
        "order_id": order_id,
        "customer": str(customer),
        "amount": f"{config.nicepay_amount:.2f}",
        "currency": config.nicepay_currency,
    }
    own_session = session is None
    session = session or aiohttp.ClientSession(timeout=TIMEOUT)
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
        if own_session:
            await session.close()
    link = _extract_link(payload) if isinstance(payload, dict) else None
    if not link:
        raise NicePayError(f"В ответе нет ссылки на оплату: {str(payload)[:300]}")
    return link


async def check_payment(
    config: Settings,
    order_id: str,
    session: aiohttp.ClientSession | None = None,
) -> bool | None:
    if not config.nicepay_status_url:
        return None
    url = config.nicepay_status_url.format(order_id=order_id)
    own_session = session is None
    session = session or aiohttp.ClientSession(timeout=TIMEOUT)
    try:
        async with session.get(url) as response:
            if response.status >= 400:
                logger.warning("NicePay status HTTP %s", response.status)
                return None
            payload = await response.json(content_type=None)
    except (aiohttp.ClientError, ValueError) as error:
        logger.warning("NicePay status check failed: %s", error)
        return None
    finally:
        if own_session:
            await session.close()
    return extract_paid(payload)
