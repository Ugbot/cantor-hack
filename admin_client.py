"""Splice Validator REST API client — external-party topology onboarding."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from auth import CantonAuthClient
from config import CantonConfig
from keys import PartyKeyMaterial, sign_topology_hash


@dataclass
class TopologyTransaction:
    topology_tx: str
    hash_hex: str


@dataclass
class TopologyGenerateResult:
    party_id: str
    transactions: list[TopologyTransaction]


class SpliceValidatorClient:
    """C8 Splice Validator API (not the Canton gRPC Admin API)."""

    def __init__(self, config: CantonConfig, auth: CantonAuthClient) -> None:
        self._config = config
        self._auth = auth

    async def generate_topology(
        self,
        party_hint: str,
        public_key_hex: str,
    ) -> TopologyGenerateResult:
        payload = {"party_hint": party_hint, "public_key": public_key_hex}
        body = await self._post("/v0/admin/external-party/topology/generate", payload)
        txs = [
            TopologyTransaction(
                topology_tx=str(item["topology_tx"]),
                hash_hex=str(item["hash"]),
            )
            for item in body.get("topology_txs", [])
        ]
        return TopologyGenerateResult(party_id=str(body["party_id"]), transactions=txs)

    async def submit_topology(
        self,
        public_key_hex: str,
        material: PartyKeyMaterial,
        transactions: list[TopologyTransaction],
    ) -> dict[str, Any]:
        signed = [
            {
                "topology_tx": tx.topology_tx,
                "signed_hash": sign_topology_hash(material.private_key_hex, tx.hash_hex),
            }
            for tx in transactions
        ]
        payload = {"public_key": public_key_hex, "signed_topology_txs": signed}
        return await self._post("/v0/admin/external-party/topology/submit", payload)

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        headers = await self._auth.auth_headers()
        headers["Content-Type"] = "application/json"
        async with httpx.AsyncClient(base_url=self._config.admin_url, timeout=60.0) as client:
            response = await client.post(path, json=payload, headers=headers)
            if response.status_code >= 400:
                raise RuntimeError(
                    f"Splice Validator API {path} failed ({response.status_code}): {response.text}",
                )
            return response.json()
