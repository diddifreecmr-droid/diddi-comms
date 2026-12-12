from __future__ import annotations

from uuid import UUID

import httpx
import pytest

from app_base.core.errors import ApiError
from app_base.core.service_tokens import ServiceTokenClient
from app_base.core.settings import settings
from app_base.modules.calls.infra.identity_phone import IdentityPhoneDirectory, phone_directory

USER_ID = UUID("33333333-3333-3333-3333-333333333333")


def _directory(status: int, body: object, seen: list[httpx.Request] | None = None) -> IdentityPhoneDirectory:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 600})
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body)

    transport = httpx.MockTransport(handler)
    token_client = ServiceTokenClient(
        token_url="https://id.test/identity/v1/auth/service/token",
        client_id="comms-client",
        client_secret="s",
        audience="diddifree-id",
        transport=transport,
    )
    return IdentityPhoneDirectory(
        base_url="https://id.test", scope="identity:comms-phone:read", token_client=token_client, transport=transport
    )


@pytest.mark.asyncio
async def test_reads_the_number_on_the_contract_route() -> None:
    seen: list[httpx.Request] = []
    directory = _directory(200, {"user_id": str(USER_ID), "phone_e164": "+2250700000001"}, seen)

    assert await directory.phone_of(USER_ID) == "+2250700000001"
    assert seen[0].url.path == f"/internal/v1/comms/users/{USER_ID}/phone"
    assert seen[0].headers["Authorization"] == "Bearer tok"
    assert seen[0].headers["X-Client-ID"] == "comms-client"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body"),
    [
        (200, {"phone_e164": None}),
        (200, {"phone_e164": "+000123456789"}),
        (404, {"error": {"code": "USER_NOT_FOUND"}}),
    ],
)
async def test_no_usable_number(status, body) -> None:
    assert await _directory(status, body).phone_of(USER_ID) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (403, {"error": {"code": "SERVICE_SCOPE_INVALID"}}, "PHONE_DIRECTORY_AUTH_REJECTED"),
        (404, {"detail": "Not Found"}, "PHONE_DIRECTORY_UNAVAILABLE"),
        (500, {}, "PHONE_DIRECTORY_UNAVAILABLE"),
        (200, {"unexpected": True}, "PHONE_DIRECTORY_UNAVAILABLE"),
    ],
)
async def test_failures_are_errors_not_a_missing_number(status, body, code) -> None:
    with pytest.raises(ApiError) as error:
        await _directory(status, body).phone_of(USER_ID)
    assert error.value.code == code


def test_not_configured_is_a_clear_error(monkeypatch) -> None:
    monkeypatch.setattr(settings, "diddifreeid_client_secret", None)
    with pytest.raises(ApiError) as error:
        phone_directory()
    assert error.value.code == "PHONE_DIRECTORY_NOT_CONFIGURED"


def test_base_url_defaults_to_the_token_url_host(monkeypatch) -> None:
    monkeypatch.setattr(settings, "identity_service_token_url", "https://id.test/identity/v1/auth/service/token")
    monkeypatch.setattr(settings, "diddifreeid_base_url", None)
    monkeypatch.setattr(settings, "diddifreeid_client_id", "c")
    monkeypatch.setattr(settings, "diddifreeid_client_secret", "s")
    assert phone_directory().base_url == "https://id.test"
