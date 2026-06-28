"""Keycloak client-credentials JWT for Canton Admin + Ledger APIs."""

from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from config import CantonConfig


@dataclass
class IdPAuthToken:
    access_token: str
    expires_in: int
    fetched_at: float

    @property
    def is_expired(self) -> bool:
        # Refresh 30s before expiry.
        return time.time() >= self.fetched_at + self.expires_in - 30

    @property
    def authorization_header(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token}"}


class CantonAuthClient:
    """Fetch and cache OAuth2 client-credentials tokens."""

    def __init__(self, config: CantonConfig) -> None:
        self._config = config
        self._token: IdPAuthToken | None = None

    async def get_token(self, *, force_refresh: bool = False) -> IdPAuthToken:
        if self._token is not None and not self._token.is_expired and not force_refresh:
            return self._token
        if not self._config.client_secret:
            raise ValueError(
                "CANTON_CLIENT_SECRET is not set. Export credentials from the lab brief.",
            )
        data = {
            "grant_type": "client_credentials",
            "client_id": self._config.client_id,
            "client_secret": self._config.client_secret,
        }
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(self._config.token_url, data=data)
            response.raise_for_status()
            body = response.json()
        self._token = IdPAuthToken(
            access_token=body["access_token"],
            expires_in=int(body.get("expires_in", 600)),
            fetched_at=time.time(),
        )
        return self._token

    async def auth_headers(self) -> dict[str, str]:
        token = await self.get_token()
        return token.authorization_header
