from __future__ import annotations

import time
from collections import deque
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, TelegramObject


class RateLimitMiddleware(BaseMiddleware):
    """Не больше `limit` событий за `window` секунд от одного пользователя."""

    def __init__(self, limit: int = 20, window: float = 10.0) -> None:
        self.limit = limit
        self.window = window
        self._hits: dict[int, deque[float]] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is None:
            return await handler(event, data)
        now = time.monotonic()
        hits = self._hits.setdefault(user.id, deque())
        while hits and now - hits[0] > self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            if isinstance(event, CallbackQuery):
                await event.answer("Слишком часто. Подождите пару секунд.", show_alert=False)
            return None
        hits.append(now)
        if len(self._hits) > 5000:
            self._hits.clear()
        return await handler(event, data)
