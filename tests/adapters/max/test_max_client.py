"""Запросы клиента MAX без сети: httpx.MockTransport."""

import json

import httpx
import pytest

from rodnik.adapters.max.bot import MaxMessenger
from rodnik.adapters.max.client import BASE_URL, MaxApiError, MaxClient, ssl_context


def make_client(handler):
    requests = []

    def record(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return handler(request)

    return MaxClient("TOKEN", transport=httpx.MockTransport(record)), requests


async def test_token_in_header_and_new_domain():
    client, requests = make_client(lambda r: httpx.Response(200, json={"user_id": 7}))
    await client.get_me()
    assert str(requests[0].url) == f"{BASE_URL}/me"
    assert requests[0].headers["Authorization"] == "TOKEN"
    assert "access_token" not in str(requests[0].url)


async def test_get_updates_params():
    client, requests = make_client(
        lambda r: httpx.Response(200, json={"updates": [], "marker": 11})
    )
    data = await client.get_updates(10)
    params = requests[0].url.params
    assert params["marker"] == "10"
    assert params["timeout"] == "30"
    assert params["types"] == "message_created,message_callback,bot_started"
    assert data["marker"] == 11

    await client.get_updates(None)
    assert "marker" not in requests[1].url.params


async def test_send_message_to_user():
    client, requests = make_client(
        lambda r: httpx.Response(200, json={"message": {"body": {"mid": "m1"}}})
    )
    await MaxMessenger(client).send_text("42", "Ваша запись подтверждена")
    request = requests[0]
    assert request.method == "POST"
    assert request.url.path == "/messages"
    assert request.url.params["user_id"] == "42"
    assert json.loads(request.content) == {"text": "Ваша запись подтверждена"}


async def test_answer_callback_replaces_message():
    client, requests = make_client(lambda r: httpx.Response(200, json={"success": True}))
    body = {"text": "Экран", "attachments": []}
    await client.answer_callback("cb.1", body)
    assert requests[0].url.path == "/answers"
    assert requests[0].url.params["callback_id"] == "cb.1"
    assert json.loads(requests[0].content) == {"message": body}


async def test_http_error_raises():
    client, _ = make_client(
        lambda r: httpx.Response(429, json={"code": "too.many.requests", "message": "slow down"})
    )
    with pytest.raises(MaxApiError) as e:
        await client.send_message(42, {"text": "x"})
    assert e.value.status == 429


async def test_success_false_raises():
    client, _ = make_client(
        lambda r: httpx.Response(200, json={"success": False, "message": "not found"})
    )
    with pytest.raises(MaxApiError):
        await client.edit_message("mid", {"text": "x"})


def test_ssl_context_trusts_russian_root():
    names = [
        dict(x[0] for x in cert["subject"]).get("commonName")
        for cert in ssl_context().get_ca_certs()
    ]
    assert "Russian Trusted Root CA" in names
