"""Phone numbers come from DiddiFreeID, by user id (ticket 555; contract: diddifree-auth ticket 572).

The owner modules' copies are not used. No cache: a call attempt is rare and rate limited.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from app_base.core.errors import ApiError
from app_base.core.observability.context import get_request_id
from app_base.core.service_tokens import ServiceTokenClient
from app_base.core.settings import settings

_E164 = re.compile(r"\+[1-9]\d{7,14}")


@dataclass(frozen=True)
class IdentityPhoneDirectory:
    base_url: str
    scope: str
    token_client: ServiceTokenClient
    timeout_seconds: float = 5.0
    transport: httpx.AsyncBaseTransport | None = None

    async def phone_of(self, user_id: UUID) -> str | None:
        """The user's E.164 number, or None when DiddiFreeID has no usable one."""
        token = await self.token_client.access_token(self.scope)
        headers = {"Authorization": f"Bearer {token}", "X-Client-ID": self.token_client.client_id}
        request_id = get_request_id()
        if request_id:
            headers["X-Request-ID"] = request_id
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url.rstrip("/"), timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                response = await client.get(f"/internal/v1/comms/users/{user_id}/phone", headers=headers)
                if response.status_code == 404 and _error_code(response) == "USER_NOT_FOUND":
                    return None
                response.raise_for_status()
                phone = response.json()["phone_e164"]
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in {401, 403}:
                raise ApiError(
                    502, "PHONE_DIRECTORY_AUTH_REJECTED", "DiddiFreeID rejected DiddiComms phone authorization."
                ) from exc
            raise _unavailable() from exc
        except (httpx.RequestError, KeyError, TypeError, ValueError) as exc:
            raise _unavailable() from exc
        if isinstance(phone, str) and _E164.fullmatch(phone):
            return phone
        return None


def _unavailable() -> ApiError:
    return ApiError(503, "PHONE_DIRECTORY_UNAVAILABLE", "Phone numbers are temporarily unavailable.")


def _error_code(response: httpx.Response) -> str | None:
    try:
        return response.json()["error"]["code"]
    except (KeyError, TypeError, ValueError):
        return None


@lru_cache(maxsize=1)
def _token_client(token_url: str, client_id: str, client_secret: str, audience: str) -> ServiceTokenClient:
    return ServiceTokenClient(
        token_url=token_url,
        client_id=client_id,
        client_secret=client_secret,
        audience=audience,
        timeout_seconds=settings.identity_http_timeout_seconds,
    )


def phone_directory() -> IdentityPhoneDirectory:
    token_url = settings.identity_service_token_url
    client_id = settings.diddifreeid_client_id
    client_secret = settings.diddifreeid_client_secret
    base_url = settings.diddifreeid_base_url
    if not base_url and token_url:
        parts = urlsplit(token_url)
        base_url = f"{parts.scheme}://{parts.netloc}"
    if not (token_url and base_url and client_id and client_secret):
        raise ApiError(503, "PHONE_DIRECTORY_NOT_CONFIGURED", "Calls are not configured.")
    return IdentityPhoneDirectory(
        base_url=base_url,
        scope=settings.diddifreeid_phone_scope,
        token_client=_token_client(token_url, client_id, client_secret, settings.diddifreeid_audience),
        timeout_seconds=settings.identity_http_timeout_seconds,
    )
