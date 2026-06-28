"""Canton JSON Ledger API client."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import httpx

from auth import CantonAuthClient
from config import CantonConfig
from keys import PartyKeyMaterial, ledger_signature, ledger_signing_public_key


@dataclass
class LedgerExternalTopologyResult:
    party_id: str
    public_key_fingerprint: str
    multi_hash: str
    topology_transactions: list[str]


class CantonLedgerClient:
    def __init__(self, config: CantonConfig, auth: CantonAuthClient) -> None:
        self._config = config
        self._auth = auth

    def _ledger_user_id(self) -> str:
        return self._config.ledger_user_id or ""

    async def allocate_party(self, party_hint: str) -> str:
        body = await self._post(
            "/v2/parties",
            {"partyIdHint": party_hint, "userId": self._ledger_user_id()},
        )
        details = body.get("partyDetails") or {}
        party_id = details.get("party")
        if not party_id:
            raise RuntimeError(f"Unexpected allocate party response: {body}")
        return str(party_id)

    async def generate_external_topology(
        self,
        party_hint: str,
        public_key_hex: str,
    ) -> LedgerExternalTopologyResult:
        synchronizer = self._require_synchronizer()
        payload = {
            "synchronizer": synchronizer,
            "partyHint": party_hint,
            "publicKey": ledger_signing_public_key(public_key_hex),
        }
        body = await self._post("/v2/parties/external/generate-topology", payload)
        txs = [str(tx) for tx in body.get("topologyTransactions", [])]
        return LedgerExternalTopologyResult(
            party_id=str(body["partyId"]),
            public_key_fingerprint=str(body["publicKeyFingerprint"]),
            multi_hash=str(body["multiHash"]),
            topology_transactions=txs,
        )

    async def allocate_external_party(
        self,
        material: PartyKeyMaterial,
        topology: LedgerExternalTopologyResult,
    ) -> str:
        synchronizer = self._require_synchronizer()
        multi_sig = ledger_signature(
            material.private_key_hex,
            topology.multi_hash,
            topology.public_key_fingerprint,
        )
        onboarding = [{"transaction": tx} for tx in topology.topology_transactions]
        payload: dict[str, Any] = {
            "synchronizer": synchronizer,
            "onboardingTransactions": onboarding,
            "multiHashSignatures": [multi_sig],
            "waitForAllocation": True,
            "userId": self._ledger_user_id(),
        }
        body = await self._post("/v2/parties/external/allocate", payload)
        party_id = body.get("partyId")
        if not party_id:
            raise RuntimeError(f"Unexpected external allocate response: {body}")
        return str(party_id)

    async def ledger_end(self) -> int:
        body = await self._get("/v2/state/ledger-end")
        offset = body.get("offset")
        if offset is None:
            raise RuntimeError(f"Unexpected ledger-end response: {body}")
        return int(offset)

    async def active_contracts(
        self,
        *,
        party_id: str,
        interface_id: str,
        include_created_event_blob: bool = False,
    ) -> list[dict[str, Any]]:
        active_at_offset = await self.ledger_end()
        payload = {
            "filter": {
                "filtersByParty": {
                    party_id: {
                        "cumulative": [
                            {
                                "identifierFilter": {
                                    "InterfaceFilter": {
                                        "value": {
                                            "interfaceId": interface_id,
                                            "includeInterfaceView": True,
                                            "includeCreatedEventBlob": include_created_event_blob,
                                        }
                                    }
                                }
                            }
                        ]
                    }
                }
            },
            "verbose": False,
            "activeAtOffset": active_at_offset,
        }
        body = await self._post("/v2/state/active-contracts", payload)
        if isinstance(body, list):
            return body
        return list(body.get("activeContracts", body.get("result", [])))

    async def query_template_contracts(
        self,
        *,
        party_id: str,
        template_id: str,
    ) -> list[dict[str, Any]]:
        active_at_offset = await self.ledger_end()
        payload = {
            "filter": {
                "filtersByParty": {
                    party_id: {
                        "cumulative": [
                            {
                                "identifierFilter": {
                                    "TemplateFilter": {
                                        "value": {
                                            "templateId": template_id,
                                            "includeCreatedEventBlob": False,
                                        }
                                    }
                                }
                            }
                        ]
                    }
                }
            },
            "verbose": False,
            "activeAtOffset": active_at_offset,
        }
        body = await self._post("/v2/state/active-contracts", payload)
        if isinstance(body, list):
            return body
        return list(body.get("activeContracts", body.get("result", [])))

    async def submit_and_wait_for_transaction(
        self,
        *,
        act_as: list[str],
        commands: list[dict[str, Any]],
        read_as: list[str] | None = None,
        disclosed_contracts: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        command_id = str(uuid.uuid4())
        submission_id = str(uuid.uuid4())
        payload = {
            "commands": {
                "commands": commands,
                "workflowId": "",
                "userId": self._ledger_user_id(),
                "commandId": command_id,
                "deduplicationPeriod": {
                    "DeduplicationDuration": {
                        "value": {"seconds": 30, "nanos": 0},
                    },
                },
                "actAs": act_as,
                "readAs": read_as or act_as,
                "submissionId": submission_id,
                "disclosedContracts": disclosed_contracts or [],
                "domainId": "",
                "packageIdSelectionPreference": [],
            },
        }
        return await self._post("/v2/commands/submit-and-wait-for-transaction", payload)

    def _require_synchronizer(self) -> str:
        if not self._config.synchronizer_id:
            raise ValueError(
                "CANTON_SYNCHRONIZER_ID is required for Ledger JSON external-party topology. "
                "Obtain the synchronizer id from C8 mentors or DevNet scan.",
            )
        return self._config.synchronizer_id

    async def _get(self, path: str) -> dict[str, Any]:
        headers = await self._auth.auth_headers()
        async with httpx.AsyncClient(base_url=self._config.ledger_url, timeout=60.0) as client:
            response = await client.get(path, headers=headers)
            if response.status_code >= 400:
                raise RuntimeError(
                    f"Ledger API GET {path} failed ({response.status_code}): {response.text}",
                )
            return response.json()

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        headers = await self._auth.auth_headers()
        headers["Content-Type"] = "application/json"
        async with httpx.AsyncClient(base_url=self._config.ledger_url, timeout=120.0) as client:
            response = await client.post(path, json=payload, headers=headers)
            if response.status_code >= 400:
                raise RuntimeError(
                    f"Ledger API POST {path} failed ({response.status_code}): {response.text}",
                )
            data = response.json()
            if isinstance(data, dict):
                return data
            return {"result": data}
