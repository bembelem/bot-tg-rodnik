"""Тонкий клиент MAX Bot API на httpx. Формат запросов: docs/max-api.md."""

import asyncio
import ssl
import time
from pathlib import Path
from typing import Any

import certifi
import httpx

BASE_URL = "https://platform-api2.max.ru"
# platform-api2.max.ru подписан сертификатом Минцифры, которого нет в certifi
ROOT_CA = Path(__file__).with_name("russian_trusted_root_ca.pem")
# общий лимит API 30 запросов в секунду
MIN_INTERVAL = 1 / 30
POLL_TYPES = ("message_created", "message_callback", "bot_started")


class MaxApiError(Exception):
    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"MAX API {status}: {body[:300]}")
        self.status = status


def ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(cafile=ROOT_CA)
    return ctx


class MaxClient:
    def __init__(self, token: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={"Authorization": token},
            # long polling держит запрос до 90 секунд
            timeout=httpx.Timeout(10, read=100),
            verify=ssl_context() if transport is None else True,
            transport=transport,
        )
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def close(self) -> None:
        await self._http.aclose()

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict:
        async with self._lock:
            wait = self._last + MIN_INTERVAL - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last = time.monotonic()
        response = await self._http.request(method, path, **kwargs)
        if response.status_code != 200:
            raise MaxApiError(response.status_code, response.text)
        data = response.json()
        # PUT /messages и POST /answers отвечают 200 и success=false при ошибке
        if data.get("success") is False:
            raise MaxApiError(200, response.text)
        return data

    async def get_me(self) -> dict:
        return await self._request("GET", "/me")

    async def get_updates(
        self, marker: int | None, poll_timeout: int = 30, types: tuple[str, ...] = POLL_TYPES
    ) -> dict:
        params: dict[str, Any] = {"timeout": poll_timeout, "types": ",".join(types)}
        if marker is not None:
            params["marker"] = marker
        return await self._request("GET", "/updates", params=params)

    async def send_message(self, user_id: int | str, body: dict) -> dict:
        return await self._request("POST", "/messages", params={"user_id": user_id}, json=body)

    async def edit_message(self, message_id: str, body: dict) -> dict:
        return await self._request("PUT", "/messages", params={"message_id": message_id}, json=body)

    async def answer_callback(
        self, callback_id: str, body: dict | None = None, notification: str | None = None
    ) -> dict:
        payload: dict[str, Any] = {}
        if body is not None:
            payload["message"] = body
        if notification:
            payload["notification"] = notification
        return await self._request(
            "POST", "/answers", params={"callback_id": callback_id}, json=payload
        )
