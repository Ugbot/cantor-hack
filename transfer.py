"""Token Standard transfer via TransferFactory registry + Ledger exercise."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx

from auth import CantonAuthClient
from config import CantonConfig
from ledger_client import CantonLedgerClient


@dataclass
class TransferResult:
    update_id: str | None
    factory_id: str
    sender: str
    receiver: str
    amount: str
    message: str


class TransferService:
    def __init__(
        self,
        config: CantonConfig,
        auth: CantonAuthClient,
        ledger: CantonLedgerClient,
    ) -> None:
        self._config = config
        self._auth = auth
        self._ledger = ledger

    async def send(
        self,
        *,
        sender: str,
        receiver: str,
        amount: Decimal,
    ) -> TransferResult:
        registry_url = self._require(self._config.cc_registry_url, "CANTON_CC_REGISTRY_URL")
        instrument_admin = self._require(
            self._config.cc_instrument_admin,
            "CANTON_CC_INSTRUMENT_ADMIN",
        )

        choice_arguments = {
            "expectedAdmin": instrument_admin,
            "transfer": {
                "sender": sender,
                "receiver": receiver,
                "amount": str(amount),
                "instrumentId": {
                    "admin": instrument_admin,
                    "id": self._config.cc_instrument_id,
                },
                "requestedAt": None,
                "executeBefore": None,
                "inputHoldingCids": [],
                "meta": {"values": {}},
            },
            "extraArgs": {"context": {"values": {}}, "meta": {"values": {}}},
        }

        factory_payload = await self._registry_post(
            registry_url,
            "/registry/transfer-instruction/v1/transfer-factory",
            {
                "choiceArguments": choice_arguments,
                "excludeDebugFields": True,
            },
        )

        factory_id = str(factory_payload.get("factoryId", ""))
        if not factory_id:
            raise RuntimeError(f"Registry did not return factoryId: {factory_payload}")

        choice_context = factory_payload.get("choiceContext") or {}
        context_data = choice_context.get("choiceContextData") or {"values": {}}
        disclosed = choice_context.get("disclosedContracts") or factory_payload.get(
            "disclosedContracts",
            [],
        )

        choice_argument = {
            **choice_arguments,
            "extraArgs": {
                "context": context_data,
                "meta": {"values": {}},
            },
        }

        exercise_cmd = {
            "ExerciseCommand": {
                "templateId": self._config.interface_transfer_factory,
                "contractId": factory_id,
                "choice": "TransferFactory_Transfer",
                "choiceArgument": choice_argument,
            },
        }

        disclosed_normalized = [_normalize_disclosed(item) for item in disclosed]

        tx = await self._ledger.submit_and_wait_for_transaction(
            act_as=[sender],
            read_as=[sender, receiver],
            commands=[exercise_cmd],
            disclosed_contracts=disclosed_normalized,
        )
        update_id = (tx.get("transaction") or tx).get("updateId")

        return TransferResult(
            update_id=str(update_id) if update_id else None,
            factory_id=factory_id,
            sender=sender,
            receiver=receiver,
            amount=str(amount),
            message="Token Standard transfer submitted.",
        )

    async def _registry_post(
        self,
        registry_base: str,
        path: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        headers = await self._auth.auth_headers()
        headers["Content-Type"] = "application/json"
        url = registry_base.rstrip("/") + path
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(url, json=payload, headers=headers)
            if response.status_code >= 400:
                raise RuntimeError(
                    f"Registry POST {path} failed ({response.status_code}): {response.text}",
                )
            return response.json()

    @staticmethod
    def _require(value: str | None, env_name: str) -> str:
        if not value:
            raise ValueError(
                f"{env_name} must be set for Token Standard transfers "
                "(registry URL and CC instrument admin).",
            )
        return value


def _normalize_disclosed(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "templateId": item.get("templateId"),
        "contractId": item.get("contractId"),
        "createdEventBlob": item.get("createdEventBlob", ""),
        "synchronizerId": item.get("synchronizerId", ""),
    }
